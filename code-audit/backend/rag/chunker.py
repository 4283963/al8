import re
import logging
from dataclasses import dataclass, field

from .extractor import CodeFile

logger = logging.getLogger(__name__)


@dataclass
class CodeChunk:
    chunk_id: str
    project_id: str
    file_path: str
    language: str
    content: str
    start_line: int
    end_line: int
    chunk_type: str = "function"
    name: str = ""
    metadata: dict = field(default_factory=dict)


_SANITIZE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MIN_CHUNK_CHARS = 10


def _sanitize_content(text: str) -> str:
    text = _SANITIZE_RE.sub("", text)
    text = text.replace("\ufffd", "")
    lines = text.split("\n")
    cleaned = "\n".join(line.rstrip() for line in lines)
    return cleaned.strip()


def _is_valid_chunk(content: str) -> bool:
    if not content or len(content) < MIN_CHUNK_CHARS:
        return False
    printable = sum(1 for c in content if c.isprintable() or c in "\n\r\t ")
    if len(content) > 0 and printable / len(content) < 0.5:
        return False
    return True


def _chunk_python(code: str, file_path: str, project_id: str) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    pattern = re.compile(
        r"^((?:async\s+)?(?:def|class)\s+\w+.*?)\n((?:    .*\n)*)",
        re.MULTILINE,
    )
    idx = 0
    for match in pattern.finditer(code):
        header = match.group(1)
        body = match.group(2)
        full = header + "\n" + body

        start_line = code[:match.start()].count("\n") + 1
        end_line = code[:match.end()].count("\n") + 1

        name_match = re.search(r"(?:def|class)\s+(\w+)", header)
        name = name_match.group(1) if name_match else f"block_{idx}"

        is_class = header.strip().startswith("class ")
        chunk_type = "class" if is_class else "function"

        sanitized = _sanitize_content(full)
        if not _is_valid_chunk(sanitized):
            logger.debug("Skipping invalid python chunk %d in %s", idx, file_path)
            idx += 1
            continue

        chunks.append(CodeChunk(
            chunk_id=f"{project_id}::{file_path}::{idx}",
            project_id=project_id,
            file_path=file_path,
            language="python",
            content=sanitized,
            start_line=start_line,
            end_line=end_line,
            chunk_type=chunk_type,
            name=name,
        ))
        idx += 1

    if not chunks:
        sanitized = _sanitize_content(code)
        if _is_valid_chunk(sanitized):
            chunks.append(CodeChunk(
                chunk_id=f"{project_id}::{file_path}::0",
                project_id=project_id,
                file_path=file_path,
                language="python",
                content=sanitized,
                start_line=1,
                end_line=code.count("\n") + 1,
                chunk_type="module",
                name=file_path,
            ))

    return chunks


def _chunk_js_ts(code: str, file_path: str, project_id: str, language: str) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    pattern = re.compile(
        r"(?:^|\n)((?:(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s+\w+|const\s+\w+\s*=\s*(?:async\s+)?(?:\([^)]*\)|[^=])\s*=>|class\s+\w+)[^\n]*)\n((?:[ \t]+.*\n)*)",
        re.MULTILINE,
    )
    idx = 0
    for match in pattern.finditer(code):
        header = match.group(1).strip()
        body = match.group(2)
        full = header + "\n" + body

        start_line = code[:match.start()].count("\n") + 1
        end_line = code[:match.end()].count("\n") + 1

        name_match = re.search(
            r"(?:function\s+(\w+)|const\s+(\w+)|class\s+(\w+))", header
        )
        name = ""
        if name_match:
            name = name_match.group(1) or name_match.group(2) or name_match.group(3) or f"block_{idx}"

        is_class = "class " in header
        chunk_type = "class" if is_class else "function"

        sanitized = _sanitize_content(full)
        if not _is_valid_chunk(sanitized):
            logger.debug("Skipping invalid %s chunk %d in %s", language, idx, file_path)
            idx += 1
            continue

        chunks.append(CodeChunk(
            chunk_id=f"{project_id}::{file_path}::{idx}",
            project_id=project_id,
            file_path=file_path,
            language=language,
            content=sanitized,
            start_line=start_line,
            end_line=end_line,
            chunk_type=chunk_type,
            name=name,
        ))
        idx += 1

    if not chunks:
        sanitized = _sanitize_content(code)
        if _is_valid_chunk(sanitized):
            chunks.append(CodeChunk(
                chunk_id=f"{project_id}::{file_path}::0",
                project_id=project_id,
                file_path=file_path,
                language=language,
                content=sanitized,
                start_line=1,
                end_line=code.count("\n") + 1,
                chunk_type="module",
                name=file_path,
            ))

    return chunks


def _chunk_generic(code: str, file_path: str, project_id: str, language: str) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    sanitized = _sanitize_content(code)
    if not _is_valid_chunk(sanitized):
        return chunks

    lines = sanitized.split("\n")
    chunk_size = 50
    overlap = 10

    start = 0
    idx = 0
    while start < len(lines):
        end = min(start + chunk_size, len(lines))
        chunk_lines = lines[start:end]
        chunk_content = "\n".join(chunk_lines)

        if _is_valid_chunk(chunk_content):
            chunks.append(CodeChunk(
                chunk_id=f"{project_id}::{file_path}::{idx}",
                project_id=project_id,
                file_path=file_path,
                language=language,
                content=chunk_content,
                start_line=start + 1,
                end_line=end,
                chunk_type="block",
                name=f"{file_path}#L{start+1}-L{end}",
            ))

        idx += 1
        start += chunk_size - overlap
        if start >= len(lines):
            break

    return chunks


LANGUAGE_CHUNKERS = {
    "python": _chunk_python,
    "javascript": lambda c, f, p: _chunk_js_ts(c, f, p, "javascript"),
    "typescript": lambda c, f, p: _chunk_js_ts(c, f, p, "typescript"),
}


def chunk_code_file(code_file: CodeFile, project_id: str) -> list[CodeChunk]:
    try:
        chunker = LANGUAGE_CHUNKERS.get(code_file.language, _chunk_generic)
        result = chunker(code_file.content, code_file.path, project_id)
        if not result:
            logger.warning(
                "No chunks produced for %s (lang=%s, %d bytes)",
                code_file.path, code_file.language, code_file.size_bytes,
            )
        return result
    except Exception as e:
        logger.error(
            "Chunking failed for %s (lang=%s): %s — falling back to generic chunker",
            code_file.path, code_file.language, e,
        )
        try:
            return _chunk_generic(code_file.content, code_file.path, project_id, code_file.language)
        except Exception as fallback_err:
            logger.error(
                "Even generic chunker failed for %s: %s — skipping file entirely",
                code_file.path, fallback_err,
            )
            return []


def chunk_project(code_files: list[CodeFile], project_id: str) -> list[CodeChunk]:
    all_chunks: list[CodeChunk] = []
    failed_files: list[str] = []

    for cf in code_files:
        try:
            chunks = chunk_code_file(cf, project_id)
            all_chunks.extend(chunks)
        except Exception as e:
            failed_files.append(cf.path)
            logger.error(
                "Unrecoverable error chunking %s: %s — skipping",
                cf.path, e,
            )

    if failed_files:
        logger.warning(
            "Project %s: %d/%d files failed chunking: %s",
            project_id, len(failed_files), len(code_files),
            failed_files[:5],
        )

    return all_chunks
