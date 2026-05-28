import uuid
import aiofiles
import logging
import json
import shutil
from pathlib import Path
from typing import AsyncIterator

from ..rag.extractor import extract_project
from ..rag.chunker import chunk_project
from ..rag.vectorstore import VectorStore
from ..rag.chain import AuditChain
from ..rag.fix_chain import FixChain
from ..rag.patcher import CodePatcher
from ..config import settings

logger = logging.getLogger(__name__)

_vector_store: VectorStore | None = None
_audit_chain: AuditChain | None = None
_fix_chain: FixChain | None = None
_patchers: dict[str, CodePatcher] = {}
_projects_cache: dict[str, dict] = {}


def get_vector_store() -> VectorStore:
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store


def get_audit_chain() -> AuditChain:
    global _audit_chain
    if _audit_chain is None:
        _audit_chain = AuditChain(vector_store=get_vector_store())
    return _audit_chain


def get_fix_chain() -> FixChain:
    global _fix_chain
    if _fix_chain is None:
        _fix_chain = FixChain()
    return _fix_chain


def get_patcher(project_id: str) -> CodePatcher:
    if project_id not in _patchers:
        meta = _projects_cache.get(project_id)
        if not meta:
            raise ValueError(f"Project {project_id} not found")
        backup_dir = meta.get("backup_dir")
        _patchers[project_id] = CodePatcher(backup_dir)
    return _patchers[project_id]


def _progress_event(stage: str, current: int, total: int, detail: str = "") -> str:
    payload = json.dumps({
        "type": "progress",
        "stage": stage,
        "current": current,
        "total": total,
        "detail": detail,
    }, ensure_ascii=False)
    return f"data: {payload}\n\n"


async def handle_upload(filename: str, file_content: bytes) -> dict:
    project_id = str(uuid.uuid4())[:8]

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    zip_path = upload_dir / f"{project_id}_{filename}"
    async with aiofiles.open(zip_path, "wb") as f:
        await f.write(file_content)

    try:
        project = extract_project(str(zip_path), project_id)
        chunks = chunk_project(project.code_files, project_id)

        vs = get_vector_store()
        added = vs.add_chunks(chunks)

        file_paths = {cf.path: cf.original_path for cf in project.code_files}

        _projects_cache[project_id] = {
            "project_id": project_id,
            "temp_dir": project.temp_dir,
            "root_dir": str(project.root_dir),
            "file_paths": file_paths,
            "backup_dir": str(Path(project.temp_dir) / "_backups"),
        }

        result = {
            "project_id": project_id,
            "file_count": len(project.code_files),
            "chunk_count": added,
            "license_found": len(project.license_texts) > 0,
            "skipped_count": len(project.skipped_files),
            "read_errors": project.read_errors[:10],
            "message": (
                f"Successfully indexed {added} code chunks from {len(project.code_files)} files"
                + (f" ({len(project.read_errors)} warnings)" if project.read_errors else "")
            ),
        }

        logger.info(
            "Project %s: %d files, %d chunks, %d skipped, %d errors",
            project_id, len(project.code_files), added,
            len(project.skipped_files), len(project.read_errors),
        )

        return result

    finally:
        try:
            zip_path.unlink(missing_ok=True)
        except Exception:
            pass


async def handle_upload_stream(filename: str, file_content: bytes) -> AsyncIterator[str]:
    project_id = str(uuid.uuid4())[:8]

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    zip_path = upload_dir / f"{project_id}_{filename}"
    async with aiofiles.open(zip_path, "wb") as f:
        await f.write(file_content)

    try:
        yield _progress_event("extract", 0, 1, "Unzipping project...")

        project = extract_project(str(zip_path), project_id)
        total_files = len(project.code_files)

        yield _progress_event("extract", 1, 1, f"Found {total_files} code files")

        if project.read_errors:
            error_summary = project.read_errors[:3]
            yield _progress_event(
                "extract", 1, 1,
                f"Read warnings: {'; '.join(error_summary)}"
                + (f" and {len(project.read_errors) - 3} more" if len(project.read_errors) > 3 else ""),
            )

        yield _progress_event("chunk", 0, total_files, "Chunking code files...")

        all_chunks = []
        for i, cf in enumerate(project.code_files):
            try:
                from ..rag.chunker import chunk_code_file
                chunks = chunk_code_file(cf, project_id)
                all_chunks.extend(chunks)
            except Exception as e:
                logger.error("Failed to chunk %s: %s", cf.path, e)

            if (i + 1) % max(1, total_files // 10) == 0 or i == total_files - 1:
                yield _progress_event("chunk", i + 1, total_files, f"Chunked {i+1}/{total_files} files")

        total_chunks = len(all_chunks)
        yield _progress_event("embed", 0, total_chunks, f"Embedding {total_chunks} chunks...")

        vs = get_vector_store()
        added = vs.add_chunks(all_chunks)

        file_paths = {cf.path: cf.original_path for cf in project.code_files}
        _projects_cache[project_id] = {
            "project_id": project_id,
            "temp_dir": project.temp_dir,
            "root_dir": str(project.root_dir),
            "file_paths": file_paths,
            "backup_dir": str(Path(project.temp_dir) / "_backups"),
        }

        yield _progress_event("embed", total_chunks, total_chunks, f"Indexed {added} chunks")

        final_payload = json.dumps({
            "type": "complete",
            "project_id": project_id,
            "file_count": total_files,
            "chunk_count": added,
            "license_found": len(project.license_texts) > 0,
            "skipped_count": len(project.skipped_files),
            "read_errors": project.read_errors[:10],
            "message": (
                f"Successfully indexed {added} code chunks from {total_files} files"
                + (f" ({len(project.read_errors)} warnings)" if project.read_errors else "")
            ),
        }, ensure_ascii=False)
        yield f"data: {final_payload}\n\n"

    finally:
        try:
            zip_path.unlink(missing_ok=True)
        except Exception:
            pass


async def handle_audit(project_id: str, question: str) -> dict:
    chain = get_audit_chain()
    result = chain.audit(question, project_id)
    return result


async def handle_audit_stream(project_id: str, question: str):
    chain = get_audit_chain()
    async for chunk in chain.audit_stream(question, project_id):
        yield chunk


async def handle_follow_up(project_id: str, question: str) -> dict:
    chain = get_audit_chain()
    result = chain.follow_up(question, project_id)
    return result


async def handle_delete(project_id: str) -> dict:
    vs = get_vector_store()
    deleted = vs.delete_project(project_id)

    temp_dir = None
    if project_id in _projects_cache:
        temp_dir = _projects_cache[project_id].get("temp_dir")
        del _projects_cache[project_id]

    if temp_dir:
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception as e:
            logger.warning("Failed to cleanup temp dir for %s: %s", project_id, e)

    return {
        "project_id": project_id,
        "deleted_chunks": deleted,
        "message": f"Deleted {deleted} chunks for project {project_id}",
    }


def get_project_meta(project_id: str) -> dict | None:
    return _projects_cache.get(project_id)


def _resolve_original_path(project_id: str, rel_path: str) -> str:
    meta = _projects_cache.get(project_id)
    if not meta:
        raise ValueError(f"Project {project_id} not found")
    file_paths = meta.get("file_paths", {})
    original_path = file_paths.get(rel_path)
    if not original_path:
        raise ValueError(f"File not found in project: {rel_path}")
    return original_path


async def handle_preview_fix(
    project_id: str,
    rel_path: str,
    original_code: str,
    start_line: int,
    end_line: int,
    language: str,
    issue_description: str,
) -> dict:
    try:
        original_path = _resolve_original_path(project_id, rel_path)
    except ValueError as e:
        return {"success": False, "error": str(e)}

    fix_chain = get_fix_chain()
    result = fix_chain.generate_fix(
        file_path=original_path,
        original_code=original_code,
        start_line=start_line,
        end_line=end_line,
        language=language,
        issue_description=issue_description,
    )

    if not result.get("success"):
        return result

    validation = fix_chain.validate_fix(
        original_code=original_code,
        fixed_code=result["fixed_code"],
        issue_description=issue_description,
        language=language,
    )

    result["validation"] = validation
    return result


async def handle_apply_fix(
    project_id: str,
    rel_path: str,
    original_code: str,
    fixed_code: str,
    start_line_hint: int,
    create_backup: bool = True,
) -> dict:
    try:
        original_path = _resolve_original_path(project_id, rel_path)
    except ValueError as e:
        return {"success": False, "error": str(e)}

    patcher = get_patcher(project_id)
    result = patcher.apply_patch(
        file_path=original_path,
        original_code=original_code,
        fixed_code=fixed_code,
        start_line_hint=start_line_hint,
        create_backup=create_backup,
    )

    if result.get("success"):
        result["rel_path"] = rel_path

    return result


async def handle_rollback(project_id: str, rel_path: str) -> dict:
    try:
        original_path = _resolve_original_path(project_id, rel_path)
    except ValueError as e:
        return {"success": False, "error": str(e)}

    patcher = get_patcher(project_id)
    result = patcher.rollback(original_path)

    if result.get("success"):
        result["rel_path"] = rel_path

    return result


async def handle_project_info(project_id: str) -> dict | None:
    vs = get_vector_store()
    count = vs.get_project_chunk_count(project_id)
    if count == 0:
        return None
    return {
        "project_id": project_id,
        "chunk_count": count,
    }
