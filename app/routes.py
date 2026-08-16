from fastapi import APIRouter, Depends, Query, Response, status

from app.auth import Principal, current_principal
from app.config import Settings, get_settings
from app.models import (
    CompleteUploadRequest,
    FileListResponse,
    FileMetadata,
    FileWithDownload,
    UpdateFileRequest,
    UploadUrlRequest,
    UploadUrlResponse,
)
from app.repository import FileRepository
from app.service import FileService
from app.storage import ObjectStore

router = APIRouter()


def get_service() -> FileService:
    return FileService(FileRepository(), ObjectStore())


@router.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    """Liveness probe for the load balancer. Intentionally dependency-free so a
    transient AWS blip cannot cause the ALB to drain every healthy task."""
    return {"status": "ok"}


@router.post("/files/upload-url", response_model=UploadUrlResponse, tags=["files"])
def create_upload_url(
    request: UploadUrlRequest,
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
) -> UploadUrlResponse:
    return service.create_upload(principal.user_id, request)


@router.post("/files/{file_id}/complete", response_model=FileMetadata, tags=["files"])
def complete_upload(
    file_id: str,
    request: CompleteUploadRequest | None = None,
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
) -> FileMetadata:
    return service.complete_upload(principal.user_id, file_id, request or CompleteUploadRequest())


@router.get("/files/{file_id}", response_model=FileWithDownload, tags=["files"])
def get_file(
    file_id: str,
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
) -> FileWithDownload:
    return service.get_with_download_url(principal.user_id, file_id)


@router.get("/files", response_model=FileListResponse, tags=["files"])
def list_files(
    cursor: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1),
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
    settings: Settings = Depends(get_settings),
) -> FileListResponse:
    page_size = min(limit or settings.default_page_size, settings.max_page_size)
    return service.list_files(principal.user_id, page_size, cursor)


@router.patch("/files/{file_id}", response_model=FileMetadata, tags=["files"])
def update_file(
    file_id: str,
    request: UpdateFileRequest,
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
) -> FileMetadata:
    return service.update_metadata(principal.user_id, file_id, request)


@router.delete("/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["files"])
def delete_file(
    file_id: str,
    principal: Principal = Depends(current_principal),
    service: FileService = Depends(get_service),
) -> Response:
    service.delete(principal.user_id, file_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
