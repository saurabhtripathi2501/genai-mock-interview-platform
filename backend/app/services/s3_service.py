"""
Backward compatibility wrapper:
Redirects S3 operations to the Cloudflare R2 / S3 storage service.
"""

from app.services.storage_service import (
    upload_video,
    upload_video_file,
    generate_presigned_playback_url,
    extract_key_from_url,
    get_storage_client,
)

__all__ = [
    "upload_video",
    "upload_video_file",
    "generate_presigned_playback_url",
    "extract_key_from_url",
    "get_storage_client",
]