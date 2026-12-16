import os
import shutil
import uuid
from datetime import datetime
from typing import Tuple, Optional
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import HTTPException
from app.utils.logger import logger
from dotenv import load_dotenv

load_dotenv()

# Determine Storage Provider: "local", "r2", "s3", or "supabase"
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", os.getenv("AWS_ACCESS_KEY_ID"))
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", os.getenv("AWS_SECRET_ACCESS_KEY"))
R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME", os.getenv("S3_BUCKET_NAME", "mock-interview-videos"))
R2_REGION = os.getenv("R2_REGION", "auto")

# Detect default provider: if no R2 or S3 keys provided, default to "local" (zero card needed)
DEFAULT_PROVIDER = "r2" if (R2_ACCESS_KEY_ID and (R2_ACCOUNT_ID or os.getenv("R2_ENDPOINT_URL"))) else (
    "s3" if R2_ACCESS_KEY_ID else "local"
)
STORAGE_PROVIDER = os.getenv("STORAGE_PROVIDER", DEFAULT_PROVIDER).lower()

# Local storage configuration
BASE_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCAL_UPLOAD_DIR = os.getenv("LOCAL_UPLOAD_DIR", os.path.join(BASE_BACKEND_DIR, "uploads"))
SERVER_BASE_URL = os.getenv("SERVER_BASE_URL", "http://localhost:8000").rstrip("/")

# Cloud storage endpoints (R2 / S3 / Supabase)
if os.getenv("R2_ENDPOINT_URL"):
    R2_ENDPOINT_URL = os.getenv("R2_ENDPOINT_URL")
elif R2_ACCOUNT_ID:
    R2_ENDPOINT_URL = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
else:
    aws_region = os.getenv("AWS_REGION", "us-east-1")
    R2_ENDPOINT_URL = f"https://s3.{aws_region}.amazonaws.com"

# Expiry for presigned playback URLs (default: 24 hours = 86400 seconds)
DEFAULT_PRESIGNED_EXPIRY = int(os.getenv("R2_PRESIGNED_EXPIRY_SECONDS", "86400"))

_s3_client = None


def get_storage_client():
    """Lazily initialize and return the S3/R2 boto3 client."""
    global _s3_client
    if _s3_client is None:
        client_kwargs = {
            "service_name": "s3",
            "aws_access_key_id": R2_ACCESS_KEY_ID,
            "aws_secret_access_key": R2_SECRET_ACCESS_KEY,
            "region_name": R2_REGION,
            "config": Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        }
        if R2_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = R2_ENDPOINT_URL

        _s3_client = boto3.client(**client_kwargs)
        logger.info(f"Initialized Cloud storage client ({STORAGE_PROVIDER}) for bucket: {R2_BUCKET_NAME}")
    return _s3_client


def generate_presigned_playback_url(object_key: str, expires_in: int = DEFAULT_PRESIGNED_EXPIRY) -> str:
    """Generate a playback URL (local media URL or S3/R2 presigned GET URL)."""
    if STORAGE_PROVIDER == "local" or not R2_ACCESS_KEY_ID:
        clean_key = object_key.lstrip("/")
        return f"{SERVER_BASE_URL}/media/{clean_key}"

    client = get_storage_client()
    try:
        presigned_url = client.generate_presigned_url(
            ClientMethod="get_object",
            Params={
                "Bucket": R2_BUCKET_NAME,
                "Key": object_key,
                "ResponseContentType": "video/mp4",
            },
            ExpiresIn=expires_in,
        )
        return presigned_url
    except ClientError as e:
        logger.error(f"Failed to generate presigned URL for key '{object_key}': {str(e)}")
        return f"{R2_ENDPOINT_URL}/{R2_BUCKET_NAME}/{object_key}"


def extract_key_from_url(url_or_key: Optional[str]) -> Optional[str]:
    """Extract object key from a full URL or return the key if already relative."""
    if not url_or_key:
        return None
    if not url_or_key.startswith("http://") and not url_or_key.startswith("https://"):
        return url_or_key

    # Check for local media URLs (e.g. http://localhost:8000/media/interviews/...)
    if "/media/" in url_or_key:
        return url_or_key.split("/media/")[-1].split("?")[0]

    clean_url = url_or_key.split("?")[0]
    if f"/{R2_BUCKET_NAME}/" in clean_url:
        return clean_url.split(f"/{R2_BUCKET_NAME}/")[-1]

    parts = clean_url.split("/")
    if len(parts) > 3:
        return "/".join(parts[3:])
    return clean_url


async def upload_video_file(file_obj, user_id: str, content_type: str = "video/mp4") -> Tuple[str, str]:
    """
    Upload a video file to local storage or Cloudflare R2 / S3 / Supabase.
    Returns (playback_url, object_key).
    """
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    unique_id = uuid.uuid4().hex[:8]
    object_key = f"interviews/{user_id}/{timestamp}_{unique_id}.mp4"

    # --- Option A: Local Storage (Default - Zero Credit Card Required) ---
    if STORAGE_PROVIDER == "local" or not R2_ACCESS_KEY_ID:
        target_path = os.path.join(LOCAL_UPLOAD_DIR, object_key.replace("/", os.sep))
        os.makedirs(os.path.dirname(target_path), exist_ok=True)

        try:
            with open(target_path, "wb") as dest:
                if hasattr(file_obj, "read"):
                    file_obj.seek(0)
                    shutil.copyfileobj(file_obj, dest)
                elif isinstance(file_obj, (bytes, bytearray)):
                    dest.write(file_obj)
                else:
                    raise ValueError("Unsupported file_obj type for local storage")

            playback_url = f"{SERVER_BASE_URL}/media/{object_key}"
            logger.info(f"Video saved to local storage: {target_path} -> Playback: {playback_url}")
            return playback_url, object_key
        except Exception as e:
            logger.error(f"Local storage save error: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to save video locally: {str(e)}")

    # --- Option B: Cloud Storage (Cloudflare R2 / AWS S3 / Supabase) ---
    try:
        client = get_storage_client()
        logger.info(f"Uploading video for user {user_id} to cloud storage key: {object_key}")
        extra_args = {"ContentType": content_type}

        if hasattr(file_obj, "seek"):
            file_obj.seek(0)

        client.upload_fileobj(
            Fileobj=file_obj,
            Bucket=R2_BUCKET_NAME,
            Key=object_key,
            ExtraArgs=extra_args,
        )

        presigned_url = generate_presigned_playback_url(object_key)
        logger.info("Video uploaded to cloud storage. Generated presigned playback URL.")
        return presigned_url, object_key

    except Exception as e:
        logger.error(f"Cloud storage upload error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to upload video to storage: {str(e)}")


async def upload_video(file_obj, user_id: str) -> str:
    """Backward-compatible upload function returning playback URL."""
    playback_url, _ = await upload_video_file(file_obj, user_id)
    return playback_url
