import os
import json
from google.cloud import storage

GCS_BUCKET_NAME = os.environ.get("GCS_BUCKET_NAME")
GCP_SERVICE_ACCOUNT_JSON = os.environ.get("GCP_SERVICE_ACCOUNT_JSON")
GOOGLE_APPLICATION_CREDENTIALS = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
GCP_PROJECT_ID = os.environ.get("GCP_PROJECT_ID")

# Initialize client
_client = None
if GCS_BUCKET_NAME:
    try:
        if GCP_SERVICE_ACCOUNT_JSON:
            try:
                info = json.loads(GCP_SERVICE_ACCOUNT_JSON)
                _client = storage.Client.from_service_account_info(info)
                print(f"[Storage] GCS Client initialized from service account JSON environment variable.")
            except Exception as json_err:
                print(f"[Storage Error] Failed to parse GCP_SERVICE_ACCOUNT_JSON: {json_err}")
        elif GOOGLE_APPLICATION_CREDENTIALS:
            if os.path.exists(GOOGLE_APPLICATION_CREDENTIALS):
                _client = storage.Client.from_service_account_json(GOOGLE_APPLICATION_CREDENTIALS)
                print(f"[Storage] GCS Client initialized from key file: {GOOGLE_APPLICATION_CREDENTIALS}")
            else:
                print(f"[Storage Warning] GOOGLE_APPLICATION_CREDENTIALS path not found: {GOOGLE_APPLICATION_CREDENTIALS}")
        else:
            # Try default credentials (ADC)
            if GCP_PROJECT_ID:
                _client = storage.Client(project=GCP_PROJECT_ID)
            else:
                _client = storage.Client()
            print(f"[Storage] GCS Client initialized using Application Default Credentials with project '{GCP_PROJECT_ID}'.")
    except Exception as e:
        print(f"[Storage Error] Failed to initialize GCS client: {e}")

def is_gcs_enabled() -> bool:
    return _client is not None and GCS_BUCKET_NAME is not None

def get_gcs_client():
    return _client

def get_gcs_bucket_name() -> str:
    return GCS_BUCKET_NAME

def upload_file(local_path: str, blob_name: str) -> str:
    """
    Uploads a local file to GCS if enabled. Otherwise, returns the local static URL path.
    """
    if is_gcs_enabled():
        try:
            bucket = _client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(blob_name)
            # Upload file
            blob.upload_from_filename(local_path)
            # Return public GCS URL
            url = f"https://storage.googleapis.com/{GCS_BUCKET_NAME}/{blob_name}"
            print(f"[Storage] Uploaded {local_path} to GCS: {url}")
            return url
        except Exception as e:
            print(f"[Storage Error] Failed to upload {local_path} to GCS: {e}. Falling back to local URL.")
    
    # Fallback to local static URL path
    normalized_path = local_path.replace("\\", "/")
    if normalized_path.startswith("static/"):
        return "/" + normalized_path
    elif "/static/" in normalized_path:
        idx = normalized_path.find("/static/")
        return normalized_path[idx:]
    return "/" + normalized_path
