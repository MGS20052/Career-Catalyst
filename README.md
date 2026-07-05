# Career Catalyst AI - AI-Powered Job Application Assistant

An intelligent SaaS tool that automatically tailors your CV, writes cover letters, and generates follow-up emails for every job - powered by Groq (Llama 3) or OpenAI (GPT-4o).

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green)
![Groq](https://img.shields.io/badge/LLM-Groq%20|%20OpenAI-orange)
![License](https://img.shields.io/badge/License-MIT-purple)

---

## Table of Contents

- [What It Does](#what-it-does)
- [Architecture Overview](#architecture-overview)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Configuration (.env)](#configuration-env)
- [Running the Application](#running-the-application)
- [CLI Mode (Batch Processing)](#cli-mode-batch-processing)
- [API Reference](#api-reference)
- [Cloud Storage (Optional)](#cloud-storage-google-cloud-storage)
- [Tech Stack](#tech-stack)
- [Security](#security)
- [Troubleshooting](#troubleshooting)

---

## What It Does

Upload your PDF resume and Career Catalyst AI will:

1. **Parse your CV** - Extracts name, contact info, skills, experience, projects, and achievements.
2. **Scrape live job listings** - Searches LinkedIn Jobs for roles matching your keywords and target locations.
3. **Score every job (0-10)** - Uses AI to rank how well your profile fits each listing.
4. **Tailor your CV** - Rewrites bullet points and summaries to match each job`s requirements without fabricating experience.
5. **Write a cover letter** - Produces a professional, job-specific cover letter in PDF + DOCX.
6. **Draft a follow-up email** - Generates a concise follow-up email to send after applying.
7. **Package everything** - Downloads a ZIP file with all tailored documents ready to send.

---

## Architecture Overview

```
Browser / Client (static/index.html)
        |
        | HTTP (FastAPI)
        v
main_app.py  (FastAPI)
  POST /api/process-cv
  GET  /api/task-status/{id}
  GET  /api/download-zip/{id}
        |
        | Background Task
        v
tasks_processor.py  (Pipeline)
  Step 1: Extract profile + CV summary (parallel)
  Step 2: Scrape LinkedIn jobs -> fallback to cache
  Step 3: Score all jobs concurrently (AI)
  Step 4: Tailor CV + Cover Letter + Email (parallel)
  Step 5: Save results to DB + upload to GCS/local
    |                        |
    v                        v
groq_client.py          database.py
Groq / OpenAI       SQLite / PostgreSQL
LLM calls
    |
    v
storage.py
GCS / Local filesystem
```

---

## Project Structure

```
1_Ai_Agent/
|
+-- main_app.py            # FastAPI web server & API endpoints
+-- tasks_processor.py     # Core pipeline: scrape -> score -> tailor -> save
+-- groq_client.py         # LLM abstraction (Groq + OpenAI with fallback)
+-- main.py                # Document generation (DOCX/PDF) + CLI entry point
+-- database.py            # SQLite/PostgreSQL ORM helpers
+-- storage.py             # GCS upload / local fallback
|
+-- static/
|   +-- index.html         # Frontend web UI (single-page app)
|
+-- jobs.json              # Sample Java/backend job listings (fallback cache)
+-- linkedin_jobs.json     # Sample ML/AI job listings (fallback cache)
+-- india_jobs.json        # Sample India-specific job listings (fallback cache)
|
+-- .env.example           # Template for your .env (safe to commit)
+-- .env                   # Your actual secrets (NEVER commit this)
+-- .gitignore             # Protects .env, DB files, outputs from Git
+-- requirements.txt       # Python dependencies
```

---

## Prerequisites

| Requirement     | Version       | Notes                                                             |
|-----------------|---------------|-------------------------------------------------------------------|
| Python          | 3.10 or higher| https://python.org                                                |
| pip             | Latest        | Bundled with Python                                               |
| Groq API Key    | Free          | https://console.groq.com - 60 req/min free tier                  |
| OpenAI API Key  | Optional      | https://platform.openai.com - for GPT-4o                         |

You only need ONE API key - either Groq (free) or OpenAI (paid).
Groq is recommended for local testing due to its generous free tier.

---

## Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/career-catalyst-ai.git
cd career-catalyst-ai
```

### 2. Create a virtual environment

```bash
# Windows
python -m venv .venv
.venv\Scripts\activate

# macOS / Linux
python -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure your environment

```bash
# Copy the example file
copy .env.example .env        # Windows
cp .env.example .env          # macOS/Linux
```

Then open `.env` in a text editor and add your API key:

```env
GROQ_API_KEY=gsk_your_actual_key_here
```

**Never commit your `.env` file.** It is already listed in `.gitignore`.

### 5. Start the server

```bash
uvicorn main_app:app --reload --host 0.0.0.0 --port 8000
```

### 6. Open in browser

Navigate to http://localhost:8000

---

## Configuration (.env)

Copy `.env.example` to `.env` and fill in the values:

```env
# Required: at least one LLM key
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxx   # Optional

# To force Groq even when OpenAI key is present:
LLM_PROVIDER=groq

# Database - SQLite (default, no setup needed)
DATABASE_URL=sqlite:///career_catalyst.db

# Google Cloud Storage (optional - leave empty to use local storage)
GCS_BUCKET_NAME=
GCP_PROJECT_ID=
GOOGLE_APPLICATION_CREDENTIALS=
GCP_SERVICE_ACCOUNT_JSON=
```

### LLM Provider Priority

| Condition                                    | Provider Used    |
|----------------------------------------------|-----------------|
| LLM_PROVIDER=groq                            | Groq (forced)   |
| LLM_PROVIDER=openai                          | OpenAI (forced) |
| OPENAI_API_KEY is set (no LLM_PROVIDER)      | OpenAI (auto)   |
| Only GROQ_API_KEY is set                     | Groq (auto)     |

---

## Running the Application

### Web UI (Recommended)

```bash
uvicorn main_app:app --reload --host 0.0.0.0 --port 8000
```

Open http://localhost:8000 in your browser.

**How to use the UI:**
1. Upload your PDF resume
2. Enter job keywords (e.g., Java Developer, Data Scientist)
3. Enter target locations (e.g., Gurugram, Noida, Bangalore)
4. Click "Find Jobs & Tailor My CV"
5. Watch real-time progress as the AI works
6. Download all tailored documents as a ZIP

### Production Mode

```bash
uvicorn main_app:app --host 0.0.0.0 --port 8000 --workers 4
```

---

## CLI Mode (Batch Processing)

Run the pipeline from the command line for a single CV against a local jobs list:

```bash
python main.py path/to/your_resume.pdf
```

This will:
- Auto-detect your resume type (ML/AI or general engineering)
- Load jobs from linkedin_jobs.json or jobs.json
- Generate tailored CV + cover letter for each job
- Save all outputs to the outputs/ folder

**Customising job targets:**

Edit jobs.json (general roles) or linkedin_jobs.json (ML/AI roles):

```json
[
  {
    "Title": "Senior Java Developer",
    "Company": "Acme Corp",
    "Location": "Gurugram, India",
    "Link": "https://linkedin.com/jobs/view/..."
  }
]
```

---

## API Reference

### POST /api/process-cv

Start the CV processing pipeline.

**Form Data:**

| Field     | Type     | Default          | Description                     |
|-----------|----------|------------------|---------------------------------|
| file      | PDF file | required         | Your resume (PDF only)          |
| keywords  | string   | "Java Developer" | Job search keywords             |
| locations | string   | "Gurugram, Noida"| Comma-separated target locations|

**Response:**
```json
{
  "task_id": "uuid-string",
  "status": "PENDING",
  "message": "Resume processing started in the background."
}
```

---

### GET /api/task-status/{task_id}

Poll for pipeline progress and results.

**Response:**
```json
{
  "task_id": "...",
  "status": "COMPLETED",
  "step": "Done! Your tailored documents are ready.",
  "percent": 100,
  "error_message": null,
  "candidate": {
    "name": "Jane Doe",
    "email": "jane@example.com",
    "phone": "+91-9999999999",
    "location": "Noida, India",
    "linkedin": "https://linkedin.com/in/janedoe",
    "education": ["B.Tech CSE | IIT Delhi | 2022"],
    "achievements": ["AWS Certified Developer"]
  },
  "matches": [
    {
      "title": "Senior Java Developer",
      "company": "Acme Corp",
      "location": "Gurugram",
      "score": 9,
      "reasoning": "Strong Java + Spring Boot match with microservices experience.",
      "doc_links": {
        "cv_docx": "/static/outputs/.../tailored_cv.docx",
        "cv_pdf": "/static/outputs/.../tailored_cv.pdf",
        "cover_letter_docx": "/static/outputs/.../cover_letter.docx",
        "cover_letter_pdf": "/static/outputs/.../cover_letter.pdf",
        "follow_up_email_docx": "/static/outputs/.../follow_up_email.docx",
        "follow_up_email_pdf": "/static/outputs/.../follow_up_email.pdf"
      }
    }
  ]
}
```

Status values: PENDING | PROCESSING | COMPLETED | FAILED

---

### GET /api/download-zip/{task_id}

Download all tailored documents for a task as a single ZIP file.

---

## Cloud Storage (Google Cloud Storage)

By default, documents are stored locally in static/outputs/. To enable GCS:

1. Create a GCS bucket in https://console.cloud.google.com/
2. Create a Service Account with the Storage Object Admin role
3. Download the service account JSON key
4. Set in your .env:

```env
GCS_BUCKET_NAME=your-bucket-name
GCP_PROJECT_ID=your-project-id
GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
```

**Never commit service account JSON files to Git.** They are already excluded by .gitignore.

---

## Tech Stack

| Layer                | Technology                                    |
|----------------------|-----------------------------------------------|
| Web Framework        | FastAPI + Uvicorn                             |
| Frontend             | Vanilla HTML/CSS/JS (single-page app)         |
| LLM (Primary)        | Groq - Llama 3.3 70B / 3.1 8B                |
| LLM (Optional)       | OpenAI - GPT-4o / GPT-4o-mini                |
| PDF Parsing          | pypdf                                         |
| Document Generation  | python-docx + ReportLab                       |
| Job Scraping         | Requests + BeautifulSoup4                     |
| Database             | SQLite (default) / PostgreSQL                 |
| Cloud Storage        | Google Cloud Storage (optional)               |
| Concurrency          | ThreadPoolExecutor for parallel AI calls      |

---

## Security

This project follows these security best practices:

- .env is gitignored - your API keys are never committed
- .env.example provided - a safe template with placeholder values
- No hardcoded secrets - all credentials loaded from environment variables
- Database files excluded - *.db / *.sqlite3 are gitignored
- Generated documents excluded - outputs/ and *.pdf / *.docx are gitignored
- GCP credentials excluded - *.json service account files are gitignored
- Virtual environment excluded - .venv/ is gitignored

### If you accidentally committed a secret

Immediately revoke the exposed key:
- Groq: https://console.groq.com -> API Keys -> Delete
- OpenAI: https://platform.openai.com -> API Keys -> Revoke
- GCP: https://console.cloud.google.com -> IAM -> Service Accounts -> Delete Key

Then generate a new key and update your .env file.

---

## Troubleshooting

### GROQ_API_KEY not found

Make sure your .env file exists in the project root:

```env
GROQ_API_KEY=gsk_your_key_here
```

### No jobs found / Jobs always use cached fallback

LinkedIn actively rate-limits scrapers. This is expected - the app automatically falls back to
jobs.json / linkedin_jobs.json. Edit those files with your own target jobs.

### PDF parse error

- Ensure the resume is a text-based PDF (not a scanned image)
- Try re-exporting from Word or Google Docs as PDF

### Port already in use

```bash
# Windows
netstat -ano | findstr :8000
taskkill /PID <PID> /F

# macOS/Linux
lsof -ti:8000 | xargs kill
```

### Virtual environment not activating (Windows PowerShell)

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.venv\Scripts\Activate.ps1
```

---

## Installing Dependencies

If requirements.txt is not present, install manually:

```bash
pip install fastapi uvicorn python-dotenv groq openai pypdf python-docx reportlab requests beautifulsoup4 google-cloud-storage psycopg2-binary
```

To generate requirements.txt from your environment:

```bash
pip freeze > requirements.txt
```

---

## License

This project is licensed under the MIT License.

---

Made with love using Groq Llama 3 + FastAPI
