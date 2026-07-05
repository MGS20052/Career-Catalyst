import os
import re
import time
import json
import shutil
import urllib.parse
import traceback
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup

from database import (
    update_task_progress,
    save_candidate_profile,
    save_job_match
)
from groq_client import (
    evaluate_cv_against_job,
    generate_tailored_cv,
    generate_cover_letter,
    generate_follow_up_email,
    extract_candidate_profile,
    build_cv_summary,
)
from main import (
    create_cv_docx,
    create_cv_pdf,
    create_cover_letter_docx as create_cl_docx,
    create_cover_letter_pdf as create_cl_pdf,
    create_follow_up_email_docx as create_email_docx,
    create_follow_up_email_pdf as create_email_pdf
)
from storage import upload_file


# ─── Helpers ─────────────────────────────────────────────────────────────────

def sanitize_folder_name(company: str, title: str) -> str:
    safe_company = re.sub(r'[\\/*?:"<>|]', '', company).strip()
    safe_title   = re.sub(r'[\\/*?:"<>|]', '', title).strip()
    name = f"{safe_company}_{safe_title}".replace(' ', '_').replace('&', 'and')
    return name[:80]


# ─── Job Scraping ─────────────────────────────────────────────────────────────

def scrape_linkedin_jobs(keywords: str, locations_list: list) -> list:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.linkedin.com/jobs",
    }

    all_jobs = []
    seen_ids = set()

    for loc in locations_list:
        loc = loc.strip()
        if not loc:
            continue
        url = (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={urllib.parse.quote(keywords)}"
            f"&location={urllib.parse.quote(loc)}&start=0"
        )
        try:
            resp = requests.get(url, headers=headers, timeout=10)
            if resp.status_code != 200:
                print(f"[Scraper] LinkedIn returned {resp.status_code} for {loc}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            cards = soup.find_all(class_=lambda x: x and "base-card" in x)

            for card in cards:
                title_el = card.find(class_=lambda x: x and "title" in x)
                title = title_el.text.strip() if title_el else None
                if not title:
                    continue

                link_el = card.find("a", class_=lambda x: x and "full-link" in x) or card.find("a")
                link = link_el.get("href", "N/A") if link_el else "N/A"
                if "?" in link:
                    link = link.split("?")[0]

                job_id = link.split("-")[-1] if "-" in link else link
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                company_el = card.find(
                    class_=lambda x: x and any(w in x for w in ("subtitle", "company", "brand"))
                )
                company = company_el.text.strip() if company_el else "N/A"

                loc_el   = card.find(class_=lambda x: x and "location" in x)
                location = loc_el.text.strip() if loc_el else loc

                date_el  = card.find("time")
                date     = date_el.text.strip() if date_el else "N/A"
                if date == "N/A":
                    date_el2 = card.find(class_=lambda x: x and "listdate" in x)
                    date     = date_el2.text.strip() if date_el2 else "N/A"

                all_jobs.append({
                    "Title": title, "Company": company,
                    "Location": location, "Date Posted": date, "Link": link,
                })
        except Exception as e:
            print(f"[Scraper] Error for location '{loc}': {e}")

    return all_jobs


def load_fallback_jobs(keywords: str, locations_list: list) -> list:
    """Load from local cache JSON files when live scraping fails."""
    fallback_paths = ["jobs.json", "linkedin_jobs.json", "india_jobs.json"]
    pool = []
    for p in fallback_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        pool.extend(data)
            except Exception:
                pass

    if not pool:
        return []

    # Deduplicate
    seen = set()
    unique = []
    for j in pool:
        key = j.get("Link") or f"{j.get('Company')}_{j.get('Title')}"
        if key not in seen:
            seen.add(key)
            unique.append(j)

    # Filter by keyword + location
    kw_words  = [w.lower() for w in keywords.split() if len(w) > 2]
    loc_words = [l.lower().strip() for l in locations_list if len(l.strip()) > 2]

    filtered = []
    for j in unique:
        title    = j.get("Title", "").lower()
        company  = j.get("Company", "").lower()
        location = j.get("Location", "").lower()
        kw_match  = not kw_words  or any(w in title or w in company for w in kw_words)
        loc_match = not loc_words or any(l in location for l in loc_words)
        if kw_match and loc_match:
            filtered.append(j)

    return filtered[:8] if filtered else unique[:6]


# ─── Document Generation ─────────────────────────────────────────────────────

def _generate_and_save_docs(cv_text: str, cv_summary: str, job: dict, profile: dict,
                             job_out_dir: str, task_id: str) -> dict:
    """
    Generates tailored documents using 3 parallel Groq calls (CV, cover letter, email)
    then writes all files. Returns doc_links dict.
    """
    os.makedirs(job_out_dir, exist_ok=True)

    company = job.get("Company", "N/A")
    title   = job.get("Title",   "N/A")

    # ── Run all 3 AI calls concurrently ──────────────────────────────────────
    tailored_cv_data = None
    cover_letter_data = None
    email_data = None
    errors = []

    def _get_cv():
        return generate_tailored_cv(cv_text, cv_summary, job)

    def _get_cl():
        return generate_cover_letter(cv_summary, profile, job)

    def _get_email():
        return generate_follow_up_email(profile, job)

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_cv    = pool.submit(_get_cv)
        fut_cl    = pool.submit(_get_cl)
        fut_email = pool.submit(_get_email)

        try:
            tailored_cv_data = fut_cv.result(timeout=60)
        except Exception as e:
            errors.append(f"CV tailoring error: {e}")
            traceback.print_exc()

        try:
            cover_letter_data = fut_cl.result(timeout=60)
        except Exception as e:
            errors.append(f"Cover letter error: {e}")
            cover_letter_data = {
                "salutation": "Dear Hiring Manager,",
                "body_paragraphs": [
                    f"I am writing to express my strong interest in the {title} position at {company}.",
                    "My experience and technical skills align well with the requirements of this role.",
                    "I would welcome the opportunity to discuss how I can contribute to your team."
                ],
                "sign_off": "Sincerely,"
            }

        try:
            email_data = fut_email.result(timeout=30)
        except Exception as e:
            errors.append(f"Email error: {e}")
            name = profile.get('name', 'Candidate')
            email_data = {
                "subject": f"Follow-Up: Application for {title} at {company}",
                "body": (
                    f"Dear Hiring Team,\n\nI am writing to follow up on my application for the {title} position at {company}. "
                    f"I remain very enthusiastic about this opportunity.\n\nSincerely,\n{name}"
                )
            }

    if tailored_cv_data is None:
        raise ValueError(f"CV generation failed: {'; '.join(errors)}")

    # ── Write files ───────────────────────────────────────────────────────────
    paths = {
        "cv_docx":              os.path.join(job_out_dir, "tailored_cv.docx"),
        "cv_pdf":               os.path.join(job_out_dir, "tailored_cv.pdf"),
        "cover_letter_docx":    os.path.join(job_out_dir, "cover_letter.docx"),
        "cover_letter_pdf":     os.path.join(job_out_dir, "cover_letter.pdf"),
        "follow_up_email_docx": os.path.join(job_out_dir, "follow_up_email.docx"),
        "follow_up_email_pdf":  os.path.join(job_out_dir, "follow_up_email.pdf"),
    }

    create_cv_docx(tailored_cv_data, profile, paths["cv_docx"])
    create_cv_pdf( tailored_cv_data, profile, paths["cv_pdf"])
    create_cl_docx(cover_letter_data, profile, company, title, paths["cover_letter_docx"])
    create_cl_pdf( cover_letter_data, profile, company, title, paths["cover_letter_pdf"])
    create_email_docx(email_data, profile, company, title, paths["follow_up_email_docx"])
    create_email_pdf( email_data, profile, company, title, paths["follow_up_email_pdf"])

    # ── Upload / serve links ──────────────────────────────────────────────────
    folder_name = os.path.basename(job_out_dir)
    doc_links = {}
    for key, local_path in paths.items():
        blob_name = f"outputs/{task_id}/{folder_name}/{os.path.basename(local_path)}"
        url = upload_file(local_path, blob_name)
        doc_links[key] = url

    doc_links["email_subject"] = email_data.get("subject", "")
    doc_links["email_body"]    = email_data.get("body", "")
    return doc_links


# ─── Main Pipeline ────────────────────────────────────────────────────────────

def run_cv_matching_pipeline(task_id: str, cv_text: str, keywords: str,
                              locations: str, static_dir: str):
    try:
        # ── Step 1: Extract profile + build summary IN PARALLEL ─────────────
        update_task_progress(task_id, "PROCESSING", "Parsing your CV...", 5)

        profile_result    = [None]
        cv_summary_result = [None]

        def _extract_profile():
            profile_result[0] = extract_candidate_profile(cv_text)

        def _build_summary():
            cv_summary_result[0] = build_cv_summary(cv_text)

        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_profile  = pool.submit(_extract_profile)
            fut_summary  = pool.submit(_build_summary)
            fut_profile.result()
            fut_summary.result()

        profile    = profile_result[0]
        cv_summary = cv_summary_result[0]

        save_candidate_profile(task_id, profile)
        update_task_progress(task_id, "PROCESSING", "CV parsed successfully.", 15)

        # ── Step 2: Scrape jobs ──────────────────────────────────────────────
        update_task_progress(task_id, "PROCESSING", "Searching live job listings...", 20)
        loc_list = [l.strip() for l in locations.split(",") if l.strip()] or ["Gurugram", "Noida"]

        jobs = scrape_linkedin_jobs(keywords, loc_list)
        if not jobs:
            update_task_progress(task_id, "PROCESSING",
                                 "Live scraper rate-limited. Using cached listings...", 25)
            jobs = load_fallback_jobs(keywords, loc_list)

        if not jobs:
            update_task_progress(task_id, "COMPLETED",
                                 "No jobs found. Try different keywords or locations.", 100)
            return

        target_jobs = jobs[:8]
        update_task_progress(task_id, "PROCESSING",
                             f"Found {len(target_jobs)} jobs. Scoring with AI...", 30)

        # ── Step 3: Concurrent CV evaluation (all jobs at once) ──────────────
        matches = [None] * len(target_jobs)

        def _eval_job(idx_job):
            idx, job = idx_job
            return idx, evaluate_cv_against_job(cv_summary, job)

        # Use up to 6 workers — 8b model handles concurrent calls well
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(_eval_job, (i, j)): i for i, j in enumerate(target_jobs)}
            done_count = 0
            for future in as_completed(futures):
                try:
                    idx, result = future.result()
                    matches[idx] = {"job": target_jobs[idx], **result}
                except Exception as e:
                    idx = futures[future]
                    matches[idx] = {"job": target_jobs[idx], "score": 0,
                                    "reasoning": f"Error: {e}"}
                done_count += 1
                pct = 30 + int((done_count / len(target_jobs)) * 25)
                update_task_progress(task_id, "PROCESSING",
                                     f"Scored {done_count}/{len(target_jobs)} jobs...", pct)

        # Sort by score desc
        matches = sorted([m for m in matches if m], key=lambda x: x["score"], reverse=True)

        # ── Step 4: Tailor docs for top matches ──────────────────────────────
        # Lower threshold to 4 so more jobs get tailored; cap at top 3 for speed
        qualified = [m for m in matches if m["score"] >= 4][:3]
        outputs_dir = os.path.join(static_dir, "outputs", task_id)
        os.makedirs(outputs_dir, exist_ok=True)

        if not qualified:
            # If nothing qualifies, take top 2 regardless
            qualified = matches[:2]
            update_task_progress(task_id, "PROCESSING",
                                 f"Using top {len(qualified)} matches for document tailoring...", 58)
        else:
            update_task_progress(task_id, "PROCESSING",
                                 f"Generating tailored documents for {len(qualified)} job(s)...", 58)

        # ── Concurrent document generation ───────────────────────────────────
        # Run doc generation for multiple jobs concurrently (one thread per job)
        def _tailor_job(match_item):
            m = match_item
            job     = m["job"]
            company = job.get("Company", "N/A")
            title   = job.get("Title", "N/A")
            folder  = sanitize_folder_name(company, title)
            out_dir = os.path.join(outputs_dir, folder)
            try:
                doc_links = _generate_and_save_docs(cv_text, cv_summary, job, profile, out_dir, task_id)
                m["doc_links"] = doc_links
                print(f"[Pipeline] Docs ready: {title} @ {company}")
                return m, None
            except Exception as e:
                print(f"[Pipeline] Doc gen failed for {title}: {e}")
                traceback.print_exc()
                m["doc_links"] = {}
                return m, str(e)

        # Use max_workers = number of qualified jobs (at most 3)
        max_doc_workers = min(len(qualified), 3)
        completed_doc_count = 0

        with ThreadPoolExecutor(max_workers=max_doc_workers) as pool:
            futures_docs = {pool.submit(_tailor_job, m): m for m in qualified}
            for future in as_completed(futures_docs):
                result_m, err = future.result()
                completed_doc_count += 1
                pct = 58 + int((completed_doc_count / len(qualified)) * 35)
                title = result_m["job"].get("Title", "N/A")
                company = result_m["job"].get("Company", "N/A")
                if err:
                    update_task_progress(task_id, "PROCESSING",
                                         f"Doc error for {title}, continuing...", pct)
                else:
                    update_task_progress(task_id, "PROCESSING",
                                         f"✓ Tailored docs ready: {title} at {company}", pct)

        # ── Step 5: Persist all results ──────────────────────────────────────
        for m in matches:
            save_job_match(
                task_id, m["job"], m["score"],
                m.get("reasoning", ""), m.get("doc_links", {})
            )

        update_task_progress(task_id, "COMPLETED", "Done! Your tailored documents are ready.", 100)

    except Exception as e:
        print(f"[Pipeline] Task {task_id} failed: {e}")
        traceback.print_exc()
        update_task_progress(task_id, "FAILED", f"Process failed: {e}", 100, error_message=str(e))
