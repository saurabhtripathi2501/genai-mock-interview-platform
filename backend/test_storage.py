"""
Unit tests for Storage Service.
Tests local storage URLs, presigned S3/R2 URL generation, and key extraction.
"""

import os
import sys
from unittest.mock import MagicMock, patch

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from app.services.storage_service import (
    extract_key_from_url,
    generate_presigned_playback_url,
    R2_BUCKET_NAME,
)


def test_extract_key_from_url():
    """Verify extracting object key from various URL formats."""
    # Direct object key
    key = "interviews/user123/20261028_120000_abc.mp4"
    assert extract_key_from_url(key) == key

    # Local media URL
    local_url = "http://localhost:8000/media/interviews/user123/video.mp4"
    assert extract_key_from_url(local_url) == "interviews/user123/video.mp4"

    # S3 / R2 URL with bucket in path
    url_with_bucket = f"https://myaccount.r2.cloudflarestorage.com/{R2_BUCKET_NAME}/interviews/user123/video.mp4"
    assert extract_key_from_url(url_with_bucket) == "interviews/user123/video.mp4"

    # Presigned URL with query parameters
    presigned_url = f"https://myaccount.r2.cloudflarestorage.com/{R2_BUCKET_NAME}/interviews/user123/video.mp4?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=test"
    assert extract_key_from_url(presigned_url) == "interviews/user123/video.mp4"

    # None or empty
    assert extract_key_from_url(None) is None
    assert extract_key_from_url("") is None

    print("[PASS] test_extract_key_from_url")


def test_local_storage_playback_url():
    """Verify local storage generates a valid local streaming URL."""
    with patch("app.services.storage_service.STORAGE_PROVIDER", "local"):
        with patch("app.services.storage_service.R2_ACCESS_KEY_ID", None):
            url = generate_presigned_playback_url("interviews/u1/video.mp4")
            assert url == "http://localhost:8000/media/interviews/u1/video.mp4"
    print("[PASS] test_local_storage_playback_url")


def test_generate_presigned_playback_url_mocked():
    """Verify presigned URL generation with mocked boto3 client."""
    mock_client = MagicMock()
    mock_client.generate_presigned_url.return_value = (
        "https://r2.example.com/interviews/u1/video.mp4?signature=xyz"
    )

    with patch("app.services.storage_service.STORAGE_PROVIDER", "r2"):
        with patch("app.services.storage_service.R2_ACCESS_KEY_ID", "dummy_key"):
            with patch("app.services.storage_service.get_storage_client", return_value=mock_client):
                url = generate_presigned_playback_url("interviews/u1/video.mp4", expires_in=3600)
                assert "signature=xyz" in url
                mock_client.generate_presigned_url.assert_called_once_with(
                    ClientMethod="get_object",
                    Params={
                        "Bucket": R2_BUCKET_NAME,
                        "Key": "interviews/u1/video.mp4",
                        "ResponseContentType": "video/mp4",
                    },
                    ExpiresIn=3600,
                )

    print("[PASS] test_generate_presigned_playback_url_mocked")


if __name__ == "__main__":
    test_extract_key_from_url()
    test_local_storage_playback_url()
    test_generate_presigned_playback_url_mocked()
    print("\nAll storage tests passed successfully!")
