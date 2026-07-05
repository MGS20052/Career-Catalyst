import os
import sqlite3
import json
import datetime
import uuid

# Get DB Connection URL, default to local SQLite DB
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///career_catalyst.db")

def get_connection():
    """
    Returns a database connection. Automatically handles SQLite
    and supports PostgreSQL compatibility if psycopg2 is installed.
    """
    if DATABASE_URL.startswith("sqlite:///"):
        db_path = DATABASE_URL.replace("sqlite:///", "")
        conn = sqlite3.connect(db_path)
        # Enable foreign keys and row factory for dict-like cursor
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
        return conn
    elif DATABASE_URL.startswith("postgresql://") or DATABASE_URL.startswith("postgres://"):
        try:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
            return conn
        except ImportError:
            raise ImportError(
                "psycopg2 is required to connect to PostgreSQL. "
                "Run `pip install psycopg2-binary` to install it."
            )
    else:
        # Fallback to local SQLite if URL is unknown
        conn = sqlite3.connect("career_catalyst.db")
        conn.row_factory = sqlite3.Row
        return conn

def init_db():
    """
    Initializes the database schema. Runs on application startup.
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    
    # Define placeholder markers for parameters based on DB type
    placeholder = "?" if is_sqlite else "%s"
    
    # 1. Create tasks table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id VARCHAR(50) PRIMARY KEY,
        status VARCHAR(20) NOT NULL,
        step VARCHAR(100),
        percent INTEGER DEFAULT 0,
        error_message TEXT,
        created_at VARCHAR(30) NOT NULL,
        updated_at VARCHAR(30) NOT NULL
    );
    """)
    
    # 2. Create candidates table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS candidates (
        id VARCHAR(50) PRIMARY KEY,
        name VARCHAR(100),
        email VARCHAR(100),
        phone VARCHAR(50),
        location VARCHAR(100),
        linkedin VARCHAR(255),
        education TEXT,
        achievements TEXT
    );
    """)
    
    # 3. Create jobs table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS jobs (
        id VARCHAR(50) PRIMARY KEY,
        task_id VARCHAR(50) NOT NULL,
        title VARCHAR(150),
        company VARCHAR(150),
        location VARCHAR(150),
        date_posted VARCHAR(50),
        link TEXT,
        score INTEGER,
        reasoning TEXT,
        cv_docx_url TEXT,
        cv_pdf_url TEXT,
        cl_docx_url TEXT,
        cl_pdf_url TEXT,
        email_docx_url TEXT,
        email_pdf_url TEXT,
        email_subject TEXT,
        email_body TEXT,
        FOREIGN KEY (task_id) REFERENCES tasks (id) ON DELETE CASCADE
    );
    """)
    
    # Run migrations dynamically to support existing tables
    for col, col_type in [("email_docx_url", "TEXT"), ("email_pdf_url", "TEXT"), ("email_subject", "TEXT"), ("email_body", "TEXT")]:
        try:
            cursor.execute(f"ALTER TABLE jobs ADD COLUMN {col} {col_type}")
        except Exception:
            pass
            
    conn.commit()
    conn.close()
    print("Database tables initialized successfully.")

# Database operations
def create_task(task_id: str) -> str:
    now = datetime.datetime.now().isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(
        f"INSERT INTO tasks (id, status, step, percent, created_at, updated_at) VALUES ({p}, {p}, {p}, {p}, {p}, {p})",
        (task_id, "PENDING", "Queuing task...", 0, now, now)
    )
    conn.commit()
    conn.close()
    return task_id

def update_task_progress(task_id: str, status: str, step: str, percent: int, error_message: str = None):
    now = datetime.datetime.now().isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(
        f"UPDATE tasks SET status = {p}, step = {p}, percent = {p}, error_message = {p}, updated_at = {p} WHERE id = {p}",
        (status, step, percent, error_message, now, task_id)
    )
    conn.commit()
    conn.close()

def get_task_status(task_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(f"SELECT * FROM tasks WHERE id = {p}", (task_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return dict(row)

def save_candidate_profile(task_id: str, profile: dict):
    conn = get_connection()
    cursor = conn.cursor()
    
    education_json = json.dumps(profile.get("education", []))
    achievements_json = json.dumps(profile.get("achievements", []))
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    if is_sqlite:
        cursor.execute(
            "INSERT OR REPLACE INTO candidates (id, name, email, phone, location, linkedin, education, achievements) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                profile.get("name", "N/A"),
                profile.get("email", "N/A"),
                profile.get("phone", "N/A"),
                profile.get("location", "N/A"),
                profile.get("linkedin", "N/A"),
                education_json,
                achievements_json
            )
        )
    else:
        # Postgres UPSERT syntax
        cursor.execute(
            "INSERT INTO candidates (id, name, email, phone, location, linkedin, education, achievements) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, email=EXCLUDED.email, phone=EXCLUDED.phone, location=EXCLUDED.location, linkedin=EXCLUDED.linkedin, education=EXCLUDED.education, achievements=EXCLUDED.achievements",
            (
                task_id,
                profile.get("name", "N/A"),
                profile.get("email", "N/A"),
                profile.get("phone", "N/A"),
                profile.get("location", "N/A"),
                profile.get("linkedin", "N/A"),
                education_json,
                achievements_json
            )
        )
        
    conn.commit()
    conn.close()

def get_candidate_profile(task_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(f"SELECT * FROM candidates WHERE id = {p}", (task_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    
    res = dict(row)
    res["education"] = json.loads(res["education"] or "[]")
    res["achievements"] = json.loads(res["achievements"] or "[]")
    return res

def save_job_match(task_id: str, job: dict, score: int, reasoning: str, doc_links: dict) -> str:
    job_id = str(uuid.uuid4())
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(
        f"INSERT INTO jobs (id, task_id, title, company, location, date_posted, link, score, reasoning, cv_docx_url, cv_pdf_url, cl_docx_url, cl_pdf_url, email_docx_url, email_pdf_url, email_subject, email_body) "
        f"VALUES ({p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p}, {p})",
        (
            job_id,
            task_id,
            job.get("Title", "N/A"),
            job.get("Company", "N/A"),
            job.get("Location", "N/A"),
            job.get("Date Posted", "N/A"),
            job.get("Link", "N/A"),
            score,
            reasoning,
            doc_links.get("cv_docx", ""),
            doc_links.get("cv_pdf", ""),
            doc_links.get("cover_letter_docx", ""),
            doc_links.get("cover_letter_pdf", ""),
            doc_links.get("follow_up_email_docx", ""),
            doc_links.get("follow_up_email_pdf", ""),
            doc_links.get("email_subject", ""),
            doc_links.get("email_body", "")
        )
    )
    conn.commit()
    conn.close()
    return job_id

def get_job_matches(task_id: str) -> list:
    conn = get_connection()
    cursor = conn.cursor()
    
    is_sqlite = isinstance(conn, sqlite3.Connection)
    p = "?" if is_sqlite else "%s"
    
    cursor.execute(f"SELECT * FROM jobs WHERE task_id = {p} ORDER BY score DESC", (task_id,))
    rows = cursor.fetchall()
    conn.close()
    
    matches = []
    for r in rows:
        d = dict(r)
        d["doc_links"] = {}
        if d["cv_docx_url"]:
            d["doc_links"]["cv_docx"] = d["cv_docx_url"]
            d["doc_links"]["cv_pdf"] = d["cv_pdf_url"]
            d["doc_links"]["cover_letter_docx"] = d["cl_docx_url"]
            d["doc_links"]["cover_letter_pdf"] = d["cl_pdf_url"]
            d["doc_links"]["follow_up_email_docx"] = d.get("email_docx_url") or ""
            d["doc_links"]["follow_up_email_pdf"] = d.get("email_pdf_url") or ""
            d["doc_links"]["email_subject"] = d.get("email_subject") or ""
            d["doc_links"]["email_body"] = d.get("email_body") or ""
        matches.append(d)
    return matches

def get_recent_tasks() -> list:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.id, t.status, t.step, t.percent, t.created_at, c.name as candidate_name
        FROM tasks t
        LEFT JOIN candidates c ON t.id = c.id
        ORDER BY t.created_at DESC
        LIMIT 10
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]
