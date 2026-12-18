"""File upload endpoints for images and documents."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from app.core.constants import ALLOWED_DOCUMENT_TYPES, ALLOWED_IMAGE_TYPES
from app.dependencies.auth import get_current_user_optional
from app.dependencies.services import get_storage_service
from app.models.user import User
from app.schemas.upload import ApiResponse, UploadedFileData
from app.services.storage_service import StorageService

router = APIRouter(prefix="/uploads", tags=["Uploads"])


@router.post("/image", response_model=ApiResponse[UploadedFileData])
async def upload_image(
    request: Request,
    file: UploadFile = File(...),
    folder: str = Form("products"),
    storage: StorageService = Depends(get_storage_service),
    current_user: Optional[User] = Depends(get_current_user_optional),
) -> ApiResponse[UploadedFileData]:
    """Upload and validate an image to configured local or S3 storage."""
    stored = await storage.save_upload(
        file,
        folder=folder,
        allowed_types=ALLOWED_IMAGE_TYPES,
        validate_image=True,
    )
    return ApiResponse[UploadedFileData](
        message="Image uploaded",
        data=UploadedFileData(
            url=str(stored["url"]),
            path=str(stored["path"]),
            size=int(stored["size"]),
            mime_type=str(stored["mime_type"]),
        ),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/document", response_model=ApiResponse[UploadedFileData])
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    folder: str = Form("documents"),
    storage: StorageService = Depends(get_storage_service),
    current_user: Optional[User] = Depends(get_current_user_optional),
) -> ApiResponse[UploadedFileData]:
    """Upload and validate a PDF or image document to configured storage."""
    stored = await storage.save_upload(
        file,
        folder=folder,
        allowed_types=ALLOWED_DOCUMENT_TYPES,
        validate_image=False,
    )
    return ApiResponse[UploadedFileData](
        message="Document uploaded",
        data=UploadedFileData(
            url=str(stored["url"]),
            path=str(stored["path"]),
            size=int(stored["size"]),
            mime_type=str(stored["mime_type"]),
        ),
        request_id=getattr(request.state, "request_id", None),
    )
