import os
import json
import time
from typing import Optional

# ─── Client Factories ─────────────────────────────────────────────────────────

def _load_env_key(var_name: str) -> Optional[str]:
    """Read a key from environment or .env file."""
    val = os.environ.get(var_name)
    if val:
        return val
    try:
        if os.path.exists(".env"):
            with open(".env", "r") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith(var_name):
                        parts = line.split("=", 1)
                        if len(parts) == 2:
                            return parts[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def _get_provider() -> str:
    """
    Determine which LLM provider to use.
    Priority: OPENAI_API_KEY > GROQ_API_KEY
    Can be overridden by LLM_PROVIDER env var (e.g. 'openai' or 'groq').
    """
    forced = _load_env_key("LLM_PROVIDER")
    if forced:
        return forced.lower()
    if _load_env_key("OPENAI_API_KEY"):
        return "openai"
    return "groq"


# ─── Core Caller ─────────────────────────────────────────────────────────────

def _call_llm(system_msg: str, user_msg: str,
              quality: str = "high",   # "high" → best model, "fast" → lightweight model
              json_mode: bool = True,
              temperature: float = 0.2,
              max_retries: int = 3) -> str:
    """
    Universal LLM caller. Automatically picks OpenAI or Groq based on available keys.
    quality="high"  → OpenAI: gpt-4o        | Groq: llama-3.3-70b-versatile
    quality="fast"  → OpenAI: gpt-4o-mini   | Groq: llama-3.1-8b-instant
    Falls back to the other provider on failure.
    """
    provider = _get_provider()

    if provider == "openai":
        return _call_openai(system_msg, user_msg, quality, json_mode, temperature, max_retries)
    else:
        return _call_groq(system_msg, user_msg, quality, json_mode, temperature, max_retries)


def _call_openai(system_msg: str, user_msg: str,
                 quality: str = "high",
                 json_mode: bool = True,
                 temperature: float = 0.2,
                 max_retries: int = 3) -> str:
    """OpenAI caller with retry logic."""
    try:
        from openai import OpenAI
    except ImportError:
        raise ImportError("openai package not installed. Run: pip install openai")

    api_key = _load_env_key("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found in environment or .env file")

    client = OpenAI(api_key=api_key)
    model = "gpt-4o" if quality == "high" else "gpt-4o-mini"

    kwargs = dict(
        model=model,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user",   "content": user_msg},
        ],
        temperature=temperature,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    for attempt in range(max_retries):
        try:
            completion = client.chat.completions.create(**kwargs)
            return completion.choices[0].message.content
        except Exception as e:
            err = str(e).lower()
            if "rate_limit" in err or "429" in err or "too many" in err:
                wait = min(2 ** attempt, 8)
                print(f"[OpenAI] Rate-limited on {model} attempt {attempt+1}. Waiting {wait}s...")
                time.sleep(wait)
                continue
            # Try gpt-4o-mini as fallback if gpt-4o fails
            if quality == "high" and "gpt-4o-mini" not in model:
                print(f"[OpenAI] {model} failed: {e}. Trying gpt-4o-mini...")
                kwargs["model"] = "gpt-4o-mini"
                model = "gpt-4o-mini"
                continue
            raise

    raise RuntimeError("OpenAI: all retry attempts exhausted.")


def _call_groq(system_msg: str, user_msg: str,
               quality: str = "high",
               json_mode: bool = True,
               temperature: float = 0.2,
               max_retries: int = 3) -> str:
    """Groq caller with retry + model fallback."""
    try:
        from groq import Groq
    except ImportError:
        raise ImportError("groq package not installed. Run: pip install groq")

    api_key = _load_env_key("GROQ_API_KEY")
    if not api_key:
        raise ValueError(
            "GROQ_API_KEY not found. Please set it in your .env file or as an environment variable. "
            "Get a free key at https://console.groq.com/"
        )

    client = Groq(api_key=api_key)
    primary_model = "llama-3.3-70b-versatile" if quality == "high" else "llama-3.1-8b-instant"
    models_to_try = [primary_model, "llama-3.1-8b-instant"]

    kwargs = dict(
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user",   "content": user_msg},
        ],
        temperature=temperature,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    for m in models_to_try:
        for attempt in range(max_retries):
            try:
                completion = client.chat.completions.create(model=m, **kwargs)
                return completion.choices[0].message.content
            except Exception as e:
                err = str(e).lower()
                if "rate_limit" in err or "429" in err or "too many" in err:
                    wait = min(2 ** attempt, 8)
                    print(f"[Groq] Rate-limited on {m} attempt {attempt+1}. Waiting {wait}s...")
                    time.sleep(wait)
                    continue
                print(f"[Groq] Error on {m}: {e}")
                break

    raise RuntimeError("Groq: all model attempts exhausted.")


# ─── Backwards-compat shim ────────────────────────────────────────────────────

def _call_groq_legacy(system_msg, user_msg, model="llama-3.3-70b-versatile",
                      json_mode=True, temperature=0.2, max_retries=3):
    """Legacy function kept for any direct callers."""
    quality = "fast" if "8b" in model or "instant" in model else "high"
    return _call_groq(system_msg, user_msg, quality, json_mode, temperature, max_retries)


# ─── Public API ───────────────────────────────────────────────────────────────

def extract_candidate_profile(cv_text: str) -> dict:
    """Fast profile extraction using lightweight model."""
    system = "You are a precise resume parser. Output valid JSON only."
    user = f"""Extract contact details, education, and achievements from this CV.

CV Text:
{cv_text[:5000]}

Return JSON:
{{
    "name": "Full Name or N/A",
    "email": "Email or N/A",
    "phone": "Phone or N/A",
    "location": "City/Country or N/A",
    "linkedin": "LinkedIn URL or N/A",
    "education": ["Degree | Institution | Year | GPA (if available)"],
    "achievements": ["Key professional/academic achievements and certifications"]
}}"""
    try:
        result = _call_llm(system, user, quality="fast", temperature=0.1)
        return json.loads(result)
    except Exception as e:
        print(f"[Profile] Extraction failed: {e}")
        return {
            "name": "Candidate", "email": "N/A", "phone": "N/A",
            "location": "N/A", "linkedin": "N/A", "education": [], "achievements": []
        }


def build_cv_summary(cv_text: str) -> str:
    """Build a short CV summary for job matching. Called once per pipeline run."""
    system = "You are a resume analyst. Output valid JSON only."
    user = f"""Summarize this CV into a compact JSON profile for job matching.

CV:
{cv_text[:6000]}

Return JSON:
{{
    "name": "Name",
    "skills": ["list of all technical skills, tools, languages, frameworks"],
    "experience_years": <estimated total years>,
    "roles": ["Job titles held"],
    "industries": ["Industries worked in"],
    "education_level": "Highest degree"
}}"""
    try:
        result = _call_llm(system, user, quality="fast", temperature=0.1)
        data = json.loads(result)
        lines = [
            f"Name: {data.get('name', 'N/A')}",
            f"Skills: {', '.join(data.get('skills', []))}",
            f"Experience: ~{data.get('experience_years', '?')} years",
            f"Roles: {', '.join(data.get('roles', []))}",
            f"Education: {data.get('education_level', 'N/A')}",
        ]
        return "\n".join(lines)
    except Exception as e:
        print(f"[Summary] Failed: {e}, using raw text slice")
        return cv_text[:1500]


def evaluate_cv_against_job(cv_summary: str, job: dict) -> dict:
    """Score CV vs job (0-10). Uses lightweight model for speed."""
    system = "You are a technical recruiter. Output valid JSON only."
    user = f"""Score this candidate (0-10) for the job below.

Candidate Summary:
{cv_summary}

Job:
Title: {job.get('Title', 'N/A')}
Company: {job.get('Company', 'N/A')}
Location: {job.get('Location', 'N/A')}

Return JSON:
{{
    "score": <integer 0-10>,
    "reasoning": "<1-2 sentence explanation>"
}}"""
    try:
        result = _call_llm(system, user, quality="fast", temperature=0.1)
        data = json.loads(result)
        data["score"] = int(data.get("score", 0))
        return data
    except Exception as e:
        print(f"[Eval] Failed: {e}")
        return {"score": 0, "reasoning": f"Evaluation error: {e}"}


def generate_tailored_cv(cv_text: str, cv_summary: str, job: dict) -> dict:
    """Generate a tailored CV section. Uses the best quality model."""
    system = (
        "You are an expert ATS resume optimizer. "
        "Output valid JSON only. Never invent skills or experience not present in the CV. "
        "Never use placeholders like [Name], [Company], [Date]."
    )
    user = f"""Tailor this candidate's CV for the job below.

RULES:
- Use ONLY skills/experience from the original CV. Do not fabricate anything.
- Emphasize content that matches this specific job's requirements.
- Write complete, polished professional text. No placeholders.

Candidate Summary:
{cv_summary}

Full CV (for detail):
{cv_text[:5000]}

Target Job:
Title: {job.get('Title', 'N/A')}
Company: {job.get('Company', 'N/A')}
Location: {job.get('Location', 'N/A')}

Return this exact JSON:
{{
    "summary": "2-3 sentence professional summary tailored to this role",
    "skills": {{
        "languages_and_frameworks": ["relevant languages/frameworks from CV"],
        "databases_and_tools": ["relevant databases/tools from CV"],
        "devops_and_cloud": ["relevant DevOps/cloud tools from CV"]
    }},
    "experience": [
        {{
            "company": "Company name from CV",
            "role": "Role from CV",
            "duration": "Duration from CV",
            "bullets": ["3-4 tailored bullet points aligned with job requirements"]
        }}
    ],
    "projects": [
        {{
            "title": "Project name from CV",
            "tech_stack": "Tech stack",
            "bullets": ["2-3 relevant bullet points"]
        }}
    ]
}}"""
    try:
        result = _call_llm(system, user, quality="high", temperature=0.2)
        return json.loads(result)
    except Exception as e:
        raise ValueError(f"Failed to generate tailored CV: {e}")


def generate_cover_letter(cv_summary: str, profile: dict, job: dict) -> dict:
    """Generate a cover letter. Uses fast model."""
    system = (
        "You are a professional cover letter writer. "
        "Output valid JSON only. Write complete polished text. No placeholders."
    )
    user = f"""Write a professional cover letter for this candidate applying to the job below.

Candidate:
Name: {profile.get('name', 'Candidate')}
{cv_summary}

Job:
Title: {job.get('Title', 'N/A')}
Company: {job.get('Company', 'N/A')}
Location: {job.get('Location', 'N/A')}

Return this exact JSON:
{{
    "salutation": "Dear Hiring Manager,",
    "body_paragraphs": [
        "Paragraph 1: Express strong interest in the specific role at the company. Cite 1-2 key matching skills.",
        "Paragraph 2: Detail 2-3 specific experiences/projects that directly match the job requirements.",
        "Paragraph 3: Reiterate fit and request an interview."
    ],
    "sign_off": "Sincerely,"
}}"""
    try:
        result = _call_llm(system, user, quality="fast", temperature=0.3)
        return json.loads(result)
    except Exception as e:
        print(f"[CoverLetter] Failed: {e}")
        name = profile.get('name', 'Candidate')
        title = job.get('Title', 'N/A')
        company = job.get('Company', 'N/A')
        return {
            "salutation": "Dear Hiring Manager,",
            "body_paragraphs": [
                f"I am writing to express my strong interest in the {title} position at {company}.",
                f"Based on my background and skills, I believe I am well suited for this role.",
                "I would welcome the opportunity to discuss how my experience can contribute to your team."
            ],
            "sign_off": "Sincerely,"
        }


def generate_follow_up_email(profile: dict, job: dict) -> dict:
    """Generate a brief follow-up email. Uses fast model."""
    system = "You are a professional email writer. Output valid JSON only. No placeholders."
    title = job.get('Title', 'N/A')
    company = job.get('Company', 'N/A')
    name = profile.get('name', 'Candidate')
    user = f"""Write a brief professional follow-up email for a job application.

Candidate: {name}
Job Title: {title}
Company: {company}

Return JSON:
{{
    "subject": "Follow-Up: Application for {title} at {company}",
    "body": "Complete 3-4 sentence professional email. Reference the specific role. Express continued enthusiasm. No placeholders."
}}"""
    try:
        result = _call_llm(system, user, quality="fast", temperature=0.3)
        return json.loads(result)
    except Exception as e:
        print(f"[Email] Failed: {e}")
        return {
            "subject": f"Follow-Up: Application for {title} at {company}",
            "body": (
                f"Dear Hiring Team,\n\nI am writing to follow up on my application for the {title} position at {company}. "
                f"I remain very enthusiastic about this opportunity and believe my skills are an excellent match. "
                f"Please let me know if you need any additional information.\n\nSincerely,\n{name}"
            )
        }


def generate_tailored_documents(cv_text: str, job: dict) -> dict:
    """
    Legacy wrapper kept for backwards-compatibility with main.py CLI mode.
    Uses quality model for CV, fast model for cover letter and email.
    """
    system = (
        "You are an expert ATS resume optimizer and professional writer. "
        "Output valid JSON only. Never invent skills or experience not present in the CV. "
        "Never use placeholders like [Name], [Company], [Date]."
    )
    user = f"""Tailor this candidate's CV and write a cover letter + follow-up email for the job below.

RULES:
- Use ONLY skills/experience from the original CV. Do not fabricate anything.
- Write complete, polished professional text. No placeholders.

Original CV:
{cv_text[:6000]}

Target Job:
Title: {job.get('Title', 'N/A')}
Company: {job.get('Company', 'N/A')}
Location: {job.get('Location', 'N/A')}

Return this exact JSON structure:
{{
    "tailored_cv": {{
        "summary": "2-3 sentence professional summary tailored to this role",
        "skills": {{
            "languages_and_frameworks": ["relevant languages/frameworks from CV"],
            "databases_and_tools": ["relevant databases/tools from CV"],
            "devops_and_cloud": ["relevant DevOps/cloud tools from CV"]
        }},
        "experience": [
            {{
                "company": "Company name from CV",
                "role": "Role from CV",
                "duration": "Duration from CV",
                "bullets": ["3-4 tailored bullet points aligned with job requirements"]
            }}
        ],
        "projects": [
            {{
                "title": "Project name from CV",
                "tech_stack": "Tech stack",
                "bullets": ["2-3 relevant bullet points"]
            }}
        ]
    }},
    "cover_letter": {{
        "salutation": "Dear Hiring Manager,",
        "body_paragraphs": [
            "Paragraph 1: Opening — express interest in the role, cite a key matching skill.",
            "Paragraph 2: Detail 2-3 specific experiences/projects that match the job.",
            "Paragraph 3: Closing — reiterate fit and request an interview."
        ],
        "sign_off": "Sincerely,"
    }},
    "follow_up_email": {{
        "subject": "Follow-Up: Application for {job.get('Title', 'Position')} at {job.get('Company', 'Company')}",
        "body": "Complete professional email body. Reference specific skills. No placeholders."
    }}
}}"""
    try:
        result = _call_llm(system, user, quality="high", temperature=0.25)
        return json.loads(result)
    except Exception as e:
        raise ValueError(f"Failed to generate tailored documents: {e}")
