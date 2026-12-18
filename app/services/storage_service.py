"""
Local and S3-compatible object storage service with file validation.
"""
import io
import uuid
from pathlib import Path
from typing import BinaryIO, Optional

import boto3
from fastapi import UploadFile
from PIL import Image

from app.core.config import settings
from app.core.constants import ALLOWED_DOCUMENT_TYPES, ALLOWED_IMAGE_TYPES, MAX_FILE_SIZE
from app.core.exceptions import ValidationError

ALLOWED_FOLDERS = {
    "products",
    "categories",
    "brands",
    "banners",
    "delivery_proofs",
    "invoices",
    "reviews",
    "avatars",
    "documents",
}


class StorageService:
    """Handle validated file uploads to local storage or S3-compatible buckets."""

    def __init__(self) -> None:
        self.backend = settings.STORAGE_BACKEND
        self.local_root = Path(settings.LOCAL_STORAGE_PATH)
        self.local_root.mkdir(parents=True, exist_ok=True)

    def _validate_folder(self, folder: str) -> str:
        clean = folder.strip().strip("/")
        if clean not in ALLOWED_FOLDERS:
            raise ValidationError(
                message=f"Invalid folder '{folder}'. Allowed: {sorted(ALLOWED_FOLDERS)}"
            )
        return clean

    async def save_upload(
        self,
        file: UploadFile,
        *,
        folder: str,
        allowed_types: set[str],
        validate_image: bool = False,
    ) -> dict[str, str | int]:
        clean_folder = self._validate_folder(folder)
        content_type = (file.content_type or "").lower()
        if content_type not in allowed_types:
            raise ValidationError(
                message=f"Unsupported file type '{content_type}'. Allowed: {sorted(allowed_types)}"
            )

        data = await file.read()
        if not data:
            raise ValidationError(message="Uploaded file is empty")
        if len(data) > MAX_FILE_SIZE:
            raise ValidationError(
                message=f"File exceeds maximum allowed size of {MAX_FILE_SIZE // (1024 * 1024)} MB"
            )

        if validate_image:
            try:
                img = Image.open(io.BytesIO(data))
                img.verify()
            except Exception as exc:
                raise ValidationError(message="Invalid or corrupted image file") from exc

        ext = Path(file.filename or "file").suffix.lower() or ".bin"
        key = f"{clean_folder}/{uuid.uuid4().hex}{ext}"

        if self.backend == "s3" and settings.S3_ACCESS_KEY and settings.S3_SECRET_KEY:
            client = boto3.client(
                "s3",
                aws_access_key_id=settings.S3_ACCESS_KEY,
                aws_secret_access_key=settings.S3_SECRET_KEY,
                region_name=settings.S3_REGION,
                endpoint_url=settings.S3_ENDPOINT_URL or None,
            )
            client.upload_fileobj(
                io.BytesIO(data),
                settings.S3_BUCKET_NAME,
                key,
                ExtraArgs={"ContentType": content_type},
            )
            if settings.S3_PUBLIC_URL:
                url = f"{settings.S3_PUBLIC_URL.rstrip('/')}/{key}"
            else:
                url = f"https://{settings.S3_BUCKET_NAME}.s3.{settings.S3_REGION}.amazonaws.com/{key}"
        else:
            dest = self.local_root / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            url = f"{settings.LOCAL_STORAGE_URL.rstrip('/')}/{key}"

        return {
            "url": url,
            "path": key,
            "size": len(data),
            "mime_type": content_type,
        }

    def check_health(self) -> bool:
        try:
            if self.backend == "local":
                self.local_root.mkdir(parents=True, exist_ok=True)
                return self.local_root.is_dir()
            return bool(settings.S3_BUCKET_NAME)
        except Exception:
            return False


storage_service = StorageService()
