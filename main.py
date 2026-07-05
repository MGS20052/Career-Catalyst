import os
import sys
import json
import re
import datetime
import time
from pypdf import PdfReader
from groq_client import evaluate_cv_against_job, generate_tailored_documents, extract_candidate_profile

# Monkeypatch hashlib.md5 to prevent reportlab compatibility errors with older OpenSSL runtimes
import hashlib
orig_md5 = hashlib.md5
def patched_md5(*args, **kwargs):
    kwargs.pop('usedforsecurity', None)
    return orig_md5(*args, **kwargs)
hashlib.md5 = patched_md5

# Import reportlab and docx
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import letter

def extract_text_from_pdf(pdf_path: str) -> str:
    """
    Extracts all text from a PDF file using pypdf.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"CV PDF file not found at: {pdf_path}")
        
    reader = PdfReader(pdf_path)
    text = ""
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text += page_text + "\n"
            
    if not text.strip():
        raise ValueError(f"No text could be extracted from PDF: {pdf_path}")
        
    return text

def sanitize_folder_name(company: str, title: str) -> str:
    """
    Cleans company name and job title to construct a safe directory name on Windows.
    """
    safe_company = re.sub(r'[\/*?:"<>|]', '', company).strip()
    safe_title = re.sub(r'[\/*?:"<>|]', '', title).strip()
    folder_name = f"{safe_company}_{safe_title}".replace(' ', '_').replace('&', 'and')
    # Limit folder name length
    return folder_name[:100]

def create_cv_docx(cv_data, profile, output_path):
    doc = Document()
    
    # 1-inch margins
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    # Name
    p_name = doc.add_paragraph()
    p_name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_name = p_name.add_run(profile.get("name", "Candidate"))
    run_name.font.name = 'Arial'
    run_name.font.size = Pt(18)
    run_name.bold = True
    
    # Contact Info
    p_contact = doc.add_paragraph()
    p_contact.alignment = WD_ALIGN_PARAGRAPH.CENTER
    contact_parts = []
    if profile.get("email") and profile["email"] != "N/A":
        contact_parts.append(profile["email"])
    if profile.get("phone") and profile["phone"] != "N/A":
        contact_parts.append(profile["phone"])
    if profile.get("linkedin") and profile["linkedin"] != "N/A":
        contact_parts.append(profile["linkedin"])
    if profile.get("location") and profile["location"] != "N/A":
        contact_parts.append(profile["location"])
    contact_str = " | ".join(contact_parts)
    run_contact = p_contact.add_run(contact_str)
    run_contact.font.name = 'Arial'
    run_contact.font.size = Pt(10)
    
    def add_section_header(title):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(title.upper())
        run.bold = True
        run.font.name = 'Arial'
        run.font.size = Pt(11)
        
    # Profile Summary
    add_section_header("Profile Summary")
    p_sum = doc.add_paragraph()
    p_sum.paragraph_format.space_after = Pt(6)
    run_sum = p_sum.add_run(cv_data["summary"])
    run_sum.font.name = 'Arial'
    run_sum.font.size = Pt(10)
    
    # Technical Skills
    add_section_header("Technical Skills")
    skills = cv_data["skills"]
    for category, skills_list in skills.items():
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.space_after = Pt(2)
        cat_title = category.replace('_', ' ').title()
        run_cat = p.add_run(f"{cat_title}: ")
        run_cat.bold = True
        run_cat.font.name = 'Arial'
        run_cat.font.size = Pt(10)
        
        skills_str = ", ".join(skills_list) if isinstance(skills_list, list) else skills_list
        run_val = p.add_run(skills_str)
        run_val.font.name = 'Arial'
        run_val.font.size = Pt(10)
        
    # Experience
    add_section_header("Professional Experience")
    for exp in cv_data["experience"]:
        p_title = doc.add_paragraph()
        p_title.paragraph_format.space_before = Pt(6)
        p_title.paragraph_format.space_after = Pt(2)
        p_title.paragraph_format.keep_with_next = True
        
        run_role = p_title.add_run(f"{exp['role']} | {exp['company']}")
        run_role.bold = True
        run_role.font.name = 'Arial'
        run_role.font.size = Pt(10.5)
        
        run_dur = p_title.add_run(f" ({exp['duration']})")
        run_dur.font.name = 'Arial'
        run_dur.font.size = Pt(10)
        run_dur.italic = True
        
        for bullet in exp["bullets"]:
            p_b = doc.add_paragraph(style='List Bullet')
            p_b.paragraph_format.space_after = Pt(2)
            run_b = p_b.add_run(bullet)
            run_b.font.name = 'Arial'
            run_b.font.size = Pt(10)
            
    # Projects
    add_section_header("Key Projects")
    for proj in cv_data["projects"]:
        p_proj = doc.add_paragraph()
        p_proj.paragraph_format.space_before = Pt(6)
        p_proj.paragraph_format.space_after = Pt(2)
        p_proj.paragraph_format.keep_with_next = True
        
        run_title = p_proj.add_run(proj['title'])
        run_title.bold = True
        run_title.font.name = 'Arial'
        run_title.font.size = Pt(10.5)
        
        run_tech = p_proj.add_run(f" (Tech: {proj['tech_stack']})")
        run_tech.font.name = 'Arial'
        run_tech.font.size = Pt(9.5)
        run_tech.italic = True
        
        for bullet in proj["bullets"]:
            p_b = doc.add_paragraph(style='List Bullet')
            p_b.paragraph_format.space_after = Pt(2)
            run_b = p_b.add_run(bullet)
            run_b.font.name = 'Arial'
            run_b.font.size = Pt(10)
            
    # Education
    if profile.get("education"):
        add_section_header("Education")
        for line in profile["education"]:
            p_e = doc.add_paragraph(style='List Bullet')
            p_e.paragraph_format.space_after = Pt(2)
            r_e = p_e.add_run(line)
            r_e.font.name = 'Arial'
            r_e.font.size = Pt(10)
        
    # Achievements
    if profile.get("achievements"):
        add_section_header("Academic Achievements & Certifications")
        for ach in profile["achievements"]:
            p_ach = doc.add_paragraph(style='List Bullet')
            p_ach.paragraph_format.space_after = Pt(2)
            r_ach = p_ach.add_run(ach)
            r_ach.font.name = 'Arial'
            r_ach.font.size = Pt(10)
        
    doc.save(output_path)

def create_cv_pdf(cv_data, profile, output_path):
    doc = SimpleDocTemplate(output_path, pagesize=letter,
                            rightMargin=54, leftMargin=54,
                            topMargin=54, bottomMargin=54)
    story = []
    styles = getSampleStyleSheet()
    
    style_name = ParagraphStyle(
        'CVName', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=18, leading=22,
        alignment=TA_CENTER, spaceAfter=4
    )
    style_contact = ParagraphStyle(
        'CVContact', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9, leading=11,
        alignment=TA_CENTER, spaceAfter=12
    )
    style_section = ParagraphStyle(
        'CVSection', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=11, leading=14,
        spaceBefore=10, spaceAfter=4, keepWithNext=True
    )
    style_body = ParagraphStyle(
        'CVBody', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9.5, leading=13,
        spaceAfter=4
    )
    style_bullet = ParagraphStyle(
        'CVBullet', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9.5, leading=13,
        leftIndent=15, firstLineIndent=-10, spaceAfter=2
    )
    style_bold_body = ParagraphStyle(
        'CVBoldBody', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=10, leading=13,
        spaceAfter=2, keepWithNext=True
    )
    
    story.append(Paragraph(profile.get("name", "Candidate"), style_name))
    
    contact_parts = []
    if profile.get("email") and profile["email"] != "N/A":
        contact_parts.append(profile["email"])
    if profile.get("phone") and profile["phone"] != "N/A":
        contact_parts.append(profile["phone"])
    if profile.get("linkedin") and profile["linkedin"] != "N/A":
        contact_parts.append(profile["linkedin"])
    if profile.get("location") and profile["location"] != "N/A":
        contact_parts.append(profile["location"])
    contact_text = " &nbsp;|&nbsp; ".join(contact_parts)
    story.append(Paragraph(contact_text, style_contact))
    
    story.append(Paragraph("PROFILE SUMMARY", style_section))
    story.append(Paragraph(cv_data["summary"], style_body))
    
    story.append(Paragraph("TECHNICAL SKILLS", style_section))
    for category, skills_list in cv_data["skills"].items():
        skills_str = ", ".join(skills_list) if isinstance(skills_list, list) else skills_list
        cat_name = category.replace('_', ' ').title()
        p_text = f"<b>{cat_name}:</b> {skills_str}"
        story.append(Paragraph(p_text, style_body))
        
    story.append(Paragraph("PROFESSIONAL EXPERIENCE", style_section))
    for exp in cv_data["experience"]:
        title_line = f"<b>{exp['role']}</b> &nbsp;|&nbsp; {exp['company']} <font color='#555555'><i>({exp['duration']})</i></font>"
        story.append(Paragraph(title_line, style_bold_body))
        for bullet in exp["bullets"]:
            story.append(Paragraph(f"&bull; {bullet}", style_bullet))
            
    story.append(Paragraph("KEY PROJECTS", style_section))
    for proj in cv_data["projects"]:
        title_line = f"<b>{proj['title']}</b> <font color='#555555'><i>(Tech: {proj['tech_stack']})</i></font>"
        story.append(Paragraph(title_line, style_bold_body))
        for bullet in proj["bullets"]:
            story.append(Paragraph(f"&bull; {bullet}", style_bullet))
            
    if profile.get("education"):
        story.append(Paragraph("EDUCATION", style_section))
        for edu in profile["education"]:
            story.append(Paragraph(f"&bull; <b>{edu}</b>", style_bullet))
    
    if profile.get("achievements"):
        story.append(Paragraph("ACADEMIC ACHIEVEMENTS & CERTIFICATIONS", style_section))
        for ach in profile["achievements"]:
            story.append(Paragraph(f"&bull; {ach}", style_bullet))
            
    doc.build(story)

def normalize_cover_letter_data(cl_data):
    """
    Safely normalizes cover letter data whether it's returned as a raw string
    or a dictionary with varying keys.
    """
    if isinstance(cl_data, str):
        paragraphs = [p.strip() for p in cl_data.split('\n\n') if p.strip()]
        salutation = "Dear Hiring Manager,"
        sign_off = "Sincerely,"
        body = paragraphs
        if paragraphs and (paragraphs[0].startswith("Dear") or paragraphs[0].endswith(",") or paragraphs[0].endswith(":")):
            salutation = paragraphs[0]
            body = paragraphs[1:]
        if body and (body[-1].rstrip(',').lower() in ["sincerely", "best regards", "warm regards", "regards", "respectfully"]):
            sign_off = body[-1]
            body = body[:-1]
        return {
            "salutation": salutation,
            "body_paragraphs": body,
            "sign_off": sign_off
        }
        
    salutation = cl_data.get("salutation") or cl_data.get("Salutation") or "Dear Hiring Manager,"
    body = cl_data.get("body_paragraphs") or cl_data.get("body") or cl_data.get("Paragraphs") or []
    if isinstance(body, str):
        body = [p.strip() for p in body.split('\n\n') if p.strip()]
    sign_off = cl_data.get("sign_off") or cl_data.get("SignOff") or cl_data.get("signoff") or "Sincerely,"
    
    return {
        "salutation": salutation,
        "body_paragraphs": body,
        "sign_off": sign_off
    }

def create_cover_letter_docx(cl_data, profile, company_name, job_title, output_path):
    cl_normalized = normalize_cover_letter_data(cl_data)
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    p_sender = doc.add_paragraph()
    p_sender.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    
    sender_parts = [profile.get("name", "Candidate")]
    if profile.get("location") and profile["location"] != "N/A":
        sender_parts.append(profile["location"])
    if profile.get("email") and profile["email"] != "N/A":
        sender_parts.append(profile["email"])
    if profile.get("phone") and profile["phone"] != "N/A":
        sender_parts.append(profile["phone"])
    sender_text = "\n".join(sender_parts) + "\n"
    
    run_s = p_sender.add_run(sender_text)
    run_s.font.name = 'Arial'
    run_s.font.size = Pt(10)
    
    p_date = doc.add_paragraph()
    run_d = p_date.add_run(datetime.date.today().strftime("%B %d, %Y"))
    run_d.font.name = 'Arial'
    run_d.font.size = Pt(10)
    
    p_rec = doc.add_paragraph()
    run_r = p_rec.add_run(f"Hiring Manager / Recruiting Team\n{company_name}\n")
    run_r.font.name = 'Arial'
    run_r.font.size = Pt(10)
    
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(6)
    p_sub.paragraph_format.space_after = Pt(6)
    run_sub = p_sub.add_run(f"Subject: Application for {job_title} position")
    run_sub.bold = True
    run_sub.font.name = 'Arial'
    run_sub.font.size = Pt(10.5)
    
    p_sal = doc.add_paragraph()
    p_sal.paragraph_format.space_after = Pt(6)
    run_sal = p_sal.add_run(cl_normalized["salutation"])
    run_sal.font.name = 'Arial'
    run_sal.font.size = Pt(10)
    
    for para in cl_normalized["body_paragraphs"]:
        p_p = doc.add_paragraph()
        p_p.paragraph_format.space_after = Pt(8)
        run_p = p_p.add_run(para)
        run_p.font.name = 'Arial'
        run_p.font.size = Pt(10)
        
    p_so = doc.add_paragraph()
    p_so.paragraph_format.space_before = Pt(12)
    run_so = p_so.add_run(f"{cl_normalized['sign_off']}\n\n{profile.get('name', 'Candidate')}")
    run_so.font.name = 'Arial'
    run_so.font.size = Pt(10)
    
    doc.save(output_path)

def create_cover_letter_pdf(cl_data, profile, company_name, job_title, output_path):
    cl_normalized = normalize_cover_letter_data(cl_data)
    doc = SimpleDocTemplate(output_path, pagesize=letter,
                            rightMargin=54, leftMargin=54,
                            topMargin=54, bottomMargin=54)
    story = []
    styles = getSampleStyleSheet()
    
    style_sender = ParagraphStyle(
        'CLSender', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9.5, leading=12,
        alignment=TA_RIGHT, spaceAfter=12
    )
    style_body = ParagraphStyle(
        'CLBody', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9.5, leading=14,
        spaceAfter=8
    )
    style_bold = ParagraphStyle(
        'CLBold', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=10, leading=14,
        spaceAfter=6
    )
    
    sender_lines = [f"<b>{profile.get('name', 'Candidate')}</b>"]
    if profile.get("location") and profile["location"] != "N/A":
        sender_lines.append(profile["location"])
    if profile.get("email") and profile["email"] != "N/A":
        sender_lines.append(profile["email"])
    if profile.get("phone") and profile["phone"] != "N/A":
        sender_lines.append(profile["phone"])
    sender_text = "<br/>".join(sender_lines)
    story.append(Paragraph(sender_text, style_sender))
    
    date_text = datetime.date.today().strftime("%B %d, %Y")
    story.append(Paragraph(date_text, style_body))
    story.append(Spacer(1, 6))
    
    rec_text = f"Hiring Manager / Recruiting Team<br/><b>{company_name}</b>"
    story.append(Paragraph(rec_text, style_body))
    story.append(Spacer(1, 6))
    
    sub_text = f"<b>Subject: Application for {job_title} position</b>"
    story.append(Paragraph(sub_text, style_bold))
    story.append(Spacer(1, 6))
    
    story.append(Paragraph(cl_normalized["salutation"], style_body))
    story.append(Spacer(1, 4))
    
    for para in cl_normalized["body_paragraphs"]:
        story.append(Paragraph(para, style_body))
        story.append(Spacer(1, 4))
        
    so_text = f"{cl_normalized['sign_off']}<br/><br/><b>{profile.get('name', 'Candidate')}</b>"
    story.append(Paragraph(so_text, style_body))
    
    doc.build(story)

def create_follow_up_email_docx(email_data, profile, company_name, job_title, output_path):
    """
    Generates a DOCX file for the follow-up email.
    """
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    p_meta = doc.add_paragraph()
    run_s = p_meta.add_run(f"Subject: {email_data.get('subject', 'Application Follow-Up')}\n")
    run_s.bold = True
    run_s.font.name = 'Arial'
    run_s.font.size = Pt(11)
    
    body_text = email_data.get('body', '')
    if isinstance(body_text, str):
        paragraphs = [p.strip() for p in body_text.split('\n') if p.strip()]
    else:
        paragraphs = body_text if isinstance(body_text, list) else []
        
    for para in paragraphs:
        p_para = doc.add_paragraph()
        p_para.paragraph_format.space_after = Pt(8)
        run_p = p_para.add_run(para)
        run_p.font.name = 'Arial'
        run_p.font.size = Pt(10)
        
    doc.save(output_path)

def create_follow_up_email_pdf(email_data, profile, company_name, job_title, output_path):
    """
    Generates a PDF file for the follow-up email.
    """
    doc = SimpleDocTemplate(output_path, pagesize=letter,
                            rightMargin=54, leftMargin=54,
                            topMargin=54, bottomMargin=54)
    story = []
    styles = getSampleStyleSheet()
    
    style_subject = ParagraphStyle(
        'EmailSubject', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=10.5, leading=14,
        spaceAfter=12
    )
    style_body = ParagraphStyle(
        'EmailBody', parent=styles['Normal'],
        fontName='Helvetica', fontSize=9.5, leading=14,
        spaceAfter=8
    )
    
    subject_text = f"<b>Subject:</b> {email_data.get('subject', 'Application Follow-Up')}"
    story.append(Paragraph(subject_text, style_subject))
    story.append(Spacer(1, 6))
    
    body_text = email_data.get('body', '')
    if isinstance(body_text, str):
        paragraphs = [p.strip() for p in body_text.split('\n') if p.strip()]
    else:
        paragraphs = body_text if isinstance(body_text, list) else []
        
    for para in paragraphs:
        story.append(Paragraph(para, style_body))
        story.append(Spacer(1, 4))
        
    doc.build(story)

def main():
    # Allow passing PDF path as argument, default to Sakshi_Jain_Java_Developer.pdf
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "Sakshi_Jain_Java_Developer.pdf"
    
    print(f"Extracting CV text from: {pdf_path}")
    try:
        cv_text = extract_text_from_pdf(pdf_path)
    except Exception as e:
        print(f"Error reading PDF: {e}")
        sys.exit(1)
        
    print("Extracting candidate profile...")
    try:
        profile = extract_candidate_profile(cv_text)
        print(f"Parsed profile for: {profile.get('name')}")
    except Exception as e:
        print(f"Error parsing profile: {e}")
        profile = {
            "name": "Candidate",
            "email": "N/A",
            "phone": "N/A",
            "location": "N/A",
            "linkedin": "N/A",
            "education": [],
            "achievements": []
        }
        
    # Choose jobs JSON: if CV has ML/AI keywords, use linkedin_jobs.json
    jobs_json_path = "jobs.json"
    normalized_text = " ".join(cv_text.lower().split())
    is_ml_ai = any(kw in normalized_text for kw in ["machine learning", "artificial intelligence", "deep learning", "nlp", "computer vision", "alex mercer", "robin gaur", "data science", "data analysis", "data analyst"])
    if is_ml_ai and os.path.exists("linkedin_jobs.json"):
        jobs_json_path = "linkedin_jobs.json"
        print("ML/AI profile detected. Using linkedin_jobs.json.")
    
    if not os.path.exists(jobs_json_path):
        print(f"Error: Job file {jobs_json_path} not found.")
        sys.exit(1)
        
    print(f"Loading jobs list from: {jobs_json_path}")
    with open(jobs_json_path, "r", encoding="utf-8") as f:
        jobs = json.load(f)
        
    if not isinstance(jobs, list):
        print("Error: The jobs JSON file must contain a list/array of job objects.")
        sys.exit(1)
        
    print("\n--- Starting Candidate CV Tailoring & Document Generation ---")
    
    for idx, job in enumerate(jobs, 1):
        company = job.get("Company", "Company").strip()
        title = job.get("Title", f"Job_{idx}").strip()
        
        print(f"\n[{idx}/{len(jobs)}] Tailoring documents for '{title}' at '{company}'...")
        
        # Sanitize folder name
        folder_name = sanitize_folder_name(company, title)
        output_dir = os.path.join("outputs", folder_name)
        os.makedirs(output_dir, exist_ok=True)
        
        try:
            # Pace requests defensively to prevent rate limits
            time.sleep(2)
            # Generate tailored content from Groq
            tailored_data = generate_tailored_documents(cv_text, job)
            
            # Paths
            cv_docx_path = os.path.join(output_dir, "tailored_cv.docx")
            cv_pdf_path = os.path.join(output_dir, "tailored_cv.pdf")
            cl_docx_path = os.path.join(output_dir, "cover_letter.docx")
            cl_pdf_path = os.path.join(output_dir, "cover_letter.pdf")
            
            # Create files
            create_cv_docx(tailored_data["tailored_cv"], profile, cv_docx_path)
            create_cv_pdf(tailored_data["tailored_cv"], profile, cv_pdf_path)
            create_cover_letter_docx(tailored_data["cover_letter"], profile, company, title, cl_docx_path)
            create_cover_letter_pdf(tailored_data["cover_letter"], profile, company, title, cl_pdf_path)
            
            print(f"  Successfully saved documents to: {output_dir}/")
            
        except Exception as e:
            print(f"  Failed to tailor documents for '{title}' at '{company}': {e}")
            
    print("\n--- All Document Tailoring Processes Completed! ---")

if __name__ == "__main__":
    main()
