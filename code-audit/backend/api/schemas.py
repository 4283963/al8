from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class UploadResponse(BaseModel):
    project_id: str
    file_count: int
    chunk_count: int
    license_found: bool
    message: str
    skipped_count: int = 0
    read_errors: list[str] = []


class AuditRequest(BaseModel):
    project_id: str
    question: str = Field(..., min_length=1, max_length=2000)
    stream: bool = False


class SourceHit(BaseModel):
    chunk_id: str
    file_path: str
    language: str
    start_line: int
    end_line: int
    chunk_type: str
    name: str
    score: float


class AuditResponse(BaseModel):
    answer: str
    sources: list[SourceHit]
    project_id: str


class ProjectInfo(BaseModel):
    project_id: str
    chunk_count: int
    created_at: Optional[datetime] = None


class DeleteResponse(BaseModel):
    project_id: str
    deleted_chunks: int
    message: str


class PreviewFixRequest(BaseModel):
    project_id: str
    rel_path: str
    original_code: str
    start_line: int
    end_line: int
    language: str
    issue_description: str = Field(..., min_length=1)


class ApplyFixRequest(BaseModel):
    project_id: str
    rel_path: str
    original_code: str
    fixed_code: str
    start_line_hint: int = 0
    create_backup: bool = True


class RollbackRequest(BaseModel):
    project_id: str
    rel_path: str


class ValidationResult(BaseModel):
    valid: bool = True
    issues: list[str] = []
    suggestions: list[str] = []


class PreviewFixResponse(BaseModel):
    success: bool
    error: Optional[str] = None
    original_code: Optional[str] = None
    fixed_code: Optional[str] = None
    file_path: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    language: Optional[str] = None
    issue_description: Optional[str] = None
    validation: Optional[ValidationResult] = None


class ApplyFixResponse(BaseModel):
    success: bool
    error: Optional[str] = None
    file_path: Optional[str] = None
    rel_path: Optional[str] = None
    backup_path: Optional[str] = None
    match_type: Optional[str] = None
    original_start: Optional[int] = None
    original_end: Optional[int] = None
    fixed_start: Optional[int] = None
    fixed_end: Optional[int] = None
    diff: Optional[list[str]] = None
    encoding: Optional[str] = None


class RollbackResponse(BaseModel):
    success: bool
    error: Optional[str] = None
    file_path: Optional[str] = None
    rel_path: Optional[str] = None
    backup_path: Optional[str] = None
    diff: Optional[list[str]] = None
