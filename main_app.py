import os
import uuid
import zipfile
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse

from database import (
    init_db,
    create_task,
    get_task_status,
    get_candidate_profile,
    get_job_matches
)
from tasks_processor import run_cv_matching_pipeline
from pypdf import PdfReader
import io

app = FastAPI(title="AI ATS SaaS", description="AI Job Matcher and Resume Tailoring SaaS")

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
OUTPUTS_DIR = os.path.join(STATIC_DIR, "outputs")

# Create directories
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(OUTPUTS_DIR, exist_ok=True)

# Database Startup
@app.on_event("startup")
def on_startup():
    init_db()

# No-cache middleware to force fresh frontend reload
@app.middleware("http")
async def add_no_cache_headers(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.endswith(".html") or path == "/" or "/static/" in path:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, public, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Helper
def extract_text_from_pdf(file_bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    text = ""
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text += page_text + "\n"
    if not text.strip():
        raise ValueError("Could not extract any text from the uploaded PDF resume.")
    return text

# API Endpoints
@app.post("/api/process-cv")
async def process_cv(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    keywords: str = Form("Java Developer"),
    locations: str = Form("Gurugram, Noida")
):
    try:
        file_bytes = await file.read()
        cv_text = extract_text_from_pdf(file_bytes)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse PDF resume: {str(e)}")
        
    # Generate unique Task ID
    task_id = str(uuid.uuid4())
    
    # Save task to Database with PENDING status
    create_task(task_id)
    
    # Enqueue background task
    background_tasks.add_task(
        run_cv_matching_pipeline,
        task_id,
        cv_text,
        keywords,
        locations,
        STATIC_DIR
    )
    
    return {"task_id": task_id, "status": "PENDING", "message": "Resume processing started in the background."}

@app.get("/api/task-status/{task_id}")
async def get_status(task_id: str):
    task = get_task_status(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
        
    profile = get_candidate_profile(task_id)
    matches = get_job_matches(task_id)
    
    return {
        "task_id": task_id,
        "status": task["status"],
        "step": task["step"],
        "percent": task["percent"],
        "error_message": task["error_message"],
        "candidate": profile,
        "matches": matches
    }

@app.get("/api/download-zip/{task_id}")
async def download_zip(task_id: str):
    """
    Zips the entire outputs folder for the given task_id containing all tailored CVs, cover letters, and follow-up emails.
    Supports Google Cloud Storage or falls back to local storage.
    """
    from storage import is_gcs_enabled, get_gcs_client, get_gcs_bucket_name
    import tempfile
    
    zip_filename = f"Tailored_Docs_{task_id}.zip"
    
    if is_gcs_enabled():
        try:
            client = get_gcs_client()
            bucket_name = get_gcs_bucket_name()
            bucket = client.bucket(bucket_name)
            
            # Check if zip already exists in GCS
            zip_blob_name = f"outputs/{task_id}/{zip_filename}"
            zip_blob = bucket.blob(zip_blob_name)
            if zip_blob.exists():
                return RedirectResponse(url=f"https://storage.googleapis.com/{bucket_name}/{zip_blob_name}")
                
            # List all blobs under outputs/{task_id}/
            prefix = f"outputs/{task_id}/"
            blobs = list(client.list_blobs(bucket_name, prefix=prefix))
            
            if not blobs:
                raise HTTPException(status_code=404, detail="No documents found for this task in GCS.")
                
            # Create a zip in a temporary file
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_file:
                tmp_zip_path = tmp_file.name
                
            try:
                with zipfile.ZipFile(tmp_zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                    for blob in blobs:
                        if blob.name == zip_blob_name:
                            continue
                        rel_path = os.path.relpath(blob.name, prefix)
                        # Download to a temporary location
                        with tempfile.NamedTemporaryFile(delete=False) as tmp_doc:
                            blob.download_to_filename(tmp_doc.name)
                            zipf.write(tmp_doc.name, rel_path)
                        try:
                            os.unlink(tmp_doc.name)
                        except Exception:
                            pass
                            
                # Upload the zip blob to GCS
                zip_blob.upload_from_filename(tmp_zip_path)
                return RedirectResponse(url=f"https://storage.googleapis.com/{bucket_name}/{zip_blob_name}")
            finally:
                try:
                    os.unlink(tmp_zip_path)
                except Exception:
                    pass
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to create ZIP package from GCS: {str(e)}")
            
    # Local fallback
    task_dir = os.path.join(OUTPUTS_DIR, task_id)
    if not os.path.exists(task_dir):
        raise HTTPException(status_code=404, detail="Task output directory not found or no documents were tailored.")
    
    zip_path = os.path.join(OUTPUTS_DIR, zip_filename)
    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, dirs, files in os.walk(task_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, task_dir)
                    zipf.write(file_path, rel_path)
                    
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=f"AI_ATS_Tailored_Documents_{task_id[:8]}.zip"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create ZIP package: {str(e)}")

# Mount static folder
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
async def root():
    # Redirect root to static index.html
    return RedirectResponse(url="/static/index.html")
