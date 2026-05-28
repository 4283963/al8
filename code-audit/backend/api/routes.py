import logging
from fastapi import APIRouter, UploadFile, File, Query, HTTPException
from fastapi.responses import StreamingResponse

from .schemas import (
    UploadResponse, AuditRequest, AuditResponse, DeleteResponse, ProjectInfo,
    PreviewFixRequest, ApplyFixRequest, RollbackRequest,
    PreviewFixResponse, ApplyFixResponse, RollbackResponse,
)
from ..services.audit_service import (
    handle_upload, handle_upload_stream,
    handle_audit, handle_audit_stream,
    handle_delete, handle_project_info,
    handle_preview_fix, handle_apply_fix, handle_rollback,
)
from ..config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["audit"])


@router.post("/upload", response_model=UploadResponse)
async def upload_project(
    file: UploadFile = File(...),
    stream: bool = Query(False),
):
    if not file.filename or not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip files are accepted")

    content = await file.read()
    max_size = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max size: {settings.max_upload_size_mb}MB",
        )

    if stream:
        return StreamingResponse(
            handle_upload_stream(file.filename, content),
            media_type="text/event-stream",
        )

    try:
        result = await handle_upload(file.filename, content)
        return UploadResponse(**result)
    except Exception as e:
        logger.exception("Upload failed")
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")


@router.post("/audit", response_model=AuditResponse)
async def audit_code(request: AuditRequest):
    if request.stream:
        return StreamingResponse(
            handle_audit_stream(request.project_id, request.question),
            media_type="text/event-stream",
        )

    try:
        result = await handle_audit(request.project_id, request.question)
        return AuditResponse(
            answer=result["answer"],
            sources=[{
                "chunk_id": s["chunk_id"],
                "file_path": s["file_path"],
                "language": s["language"],
                "start_line": s["start_line"],
                "end_line": s["end_line"],
                "chunk_type": s["chunk_type"],
                "name": s["name"],
                "score": s["score"],
            } for s in result["sources"]],
            project_id=result["project_id"],
        )
    except Exception as e:
        logger.exception("Audit failed")
        raise HTTPException(status_code=500, detail=f"Audit failed: {str(e)}")


@router.get("/projects/{project_id}", response_model=ProjectInfo)
async def get_project_info(project_id: str):
    result = await handle_project_info(project_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return ProjectInfo(**result)


@router.delete("/projects/{project_id}", response_model=DeleteResponse)
async def delete_project(project_id: str):
    result = await handle_delete(project_id)
    return DeleteResponse(**result)


@router.post("/fix/preview", response_model=PreviewFixResponse)
async def preview_fix(request: PreviewFixRequest):
    try:
        result = await handle_preview_fix(
            project_id=request.project_id,
            rel_path=request.rel_path,
            original_code=request.original_code,
            start_line=request.start_line,
            end_line=request.end_line,
            language=request.language,
            issue_description=request.issue_description,
        )
        return PreviewFixResponse(**result)
    except Exception as e:
        logger.exception("Fix preview failed")
        raise HTTPException(status_code=500, detail=f"Failed to generate fix: {str(e)}")


@router.post("/fix/apply", response_model=ApplyFixResponse)
async def apply_fix(request: ApplyFixRequest):
    try:
        result = await handle_apply_fix(
            project_id=request.project_id,
            rel_path=request.rel_path,
            original_code=request.original_code,
            fixed_code=request.fixed_code,
            start_line_hint=request.start_line_hint,
            create_backup=request.create_backup,
        )
        return ApplyFixResponse(**result)
    except Exception as e:
        logger.exception("Apply fix failed")
        raise HTTPException(status_code=500, detail=f"Failed to apply fix: {str(e)}")


@router.post("/fix/rollback", response_model=RollbackResponse)
async def rollback_fix(request: RollbackRequest):
    try:
        result = await handle_rollback(
            project_id=request.project_id,
            rel_path=request.rel_path,
        )
        return RollbackResponse(**result)
    except Exception as e:
        logger.exception("Rollback failed")
        raise HTTPException(status_code=500, detail=f"Failed to rollback: {str(e)}")
