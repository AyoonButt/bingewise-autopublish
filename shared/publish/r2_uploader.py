"""
r2_uploader.py — upload a processed video to Cloudflare R2 and return the public URL.

Upload:  r2_uploader.upload("/path/to/video.mp4")  → "https://clips.example.com/video.mp4"
Delete:  r2_uploader.delete("https://clips.example.com/video.mp4")
"""

import os
import sys
import logging

import boto3
from botocore.config import Config

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import R2_ACCOUNT_ID, R2_ACCESS_KEY, R2_SECRET_KEY, R2_BUCKET, R2_PUBLIC_BASE

log = logging.getLogger(__name__)


def _client():
    return boto3.client(
        "s3",
        endpoint_url=f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        aws_access_key_id=R2_ACCESS_KEY,
        aws_secret_access_key=R2_SECRET_KEY,
        config=Config(signature_version="s3v4"),
        region_name="auto",
    )


def upload(local_path: str) -> str:
    """Upload a file to R2 and return its public URL."""
    filename = os.path.basename(local_path)
    client = _client()

    log.info(f"Uploading {filename} to R2 bucket '{R2_BUCKET}'")
    client.upload_file(
        local_path,
        R2_BUCKET,
        filename,
        ExtraArgs={"ContentType": "video/mp4"},
    )

    url = f"{R2_PUBLIC_BASE.rstrip('/')}/{filename}"
    log.info(f"Upload complete: {url}")
    return url


def delete(url: str):
    """Delete the R2 object identified by its public URL."""
    filename = url.split("/")[-1]
    client = _client()

    log.info(f"Deleting R2 object: {filename}")
    client.delete_object(Bucket=R2_BUCKET, Key=filename)
    log.info("R2 delete OK")


# ---------------------------------------------------------------------------
# CLI: python publish/r2_uploader.py <local_path>
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("path", help="Local file to upload")
    args = parser.parse_args()
    print(upload(args.path))
