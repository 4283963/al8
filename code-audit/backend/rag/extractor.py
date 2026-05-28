import zipfile
import shutil
import tempfile
import logging
from pathlib import Path
from dataclasses import dataclass, field

import chardet

logger = logging.getLogger(__name__)

CODE_EXTENSIONS: set[str] = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".swift",
    ".kt", ".scala", ".sh", ".sql", ".html", ".css", ".scss",
    ".vue", ".svelte",
}

SKIP_DIRS: set[str] = {
    "node_modules", ".git", "__pycache__", ".venv", "venv",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
    ".idea", ".vscode", "target", "vendor", "Pods",
}

LICENSE_FILE_PATTERNS: list[str] = [
    "LICENSE", "LICENCE", "COPYING", "NOTICE",
]

BINARY_EXTENSIONS: set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".zip", ".tar", ".gz", ".rar", ".7z",
    ".mp3", ".mp4", ".avi", ".mov", ".wav",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx",
    ".pyc", ".pyd", ".so", ".dll", ".dylib", ".exe",
    ".class", ".jar", ".war",
    ".pickle", ".pkl", ".npy", ".npz",
    ".db", ".sqlite", ".sqlite3",
    ".lock", ".min.js", ".min.css",
}

FALLBACK_ENCODINGS: list[str] = [
    "utf-8",
    "utf-8-sig",
    "gbk",
    "gb2312",
    "gb18030",
    "big5",
    "shift_jis",
    "euc-jp",
    "euc-kr",
    "cp1252",
    "latin-1",
]

MAX_DETECTION_SAMPLE_BYTES = 64 * 1024

MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024


@dataclass
class CodeFile:
    path: str
    language: str
    content: str
    size_bytes: int = 0
    encoding: str = "utf-8"
    read_warnings: list[str] = field(default_factory=list)
    original_path: str = ""


@dataclass
class ExtractedProject:
    project_id: str
    root_dir: Path
    code_files: list[CodeFile] = field(default_factory=list)
    license_texts: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    read_errors: list[str] = field(default_factory=list)
    temp_dir: str = ""


EXT_TO_LANG: dict[str, str] = {
    ".py": "python", ".js": "javascript", ".ts": "typescript",
    ".jsx": "javascript", ".tsx": "typescript", ".java": "java",
    ".go": "go", ".rs": "rust", ".c": "c", ".cpp": "cpp",
    ".h": "c", ".hpp": "cpp", ".cs": "csharp", ".rb": "ruby",
    ".php": "php", ".swift": "swift", ".kt": "kotlin",
    ".scala": "scala", ".sh": "bash", ".sql": "sql",
    ".html": "html", ".css": "css", ".vue": "vue", ".svelte": "svelte",
}


def _detect_encoding(file_path: Path) -> str | None:
    try:
        raw = file_path.read_bytes()[:MAX_DETECTION_SAMPLE_BYTES]
        if not raw:
            return None
        result = chardet.detect(raw)
        confidence = result.get("confidence", 0.0)
        detected = result.get("encoding")

        if detected and confidence >= 0.7:
            logger.debug(
                "Detected encoding %s (confidence=%.2f) for %s",
                detected, confidence, file_path.name,
            )
            return detected

        if detected and confidence >= 0.5:
            logger.info(
                "Low-confidence encoding %s (%.2f) for %s, will try as fallback",
                detected, confidence, file_path.name,
            )
            return detected

        logger.debug("Encoding detection low confidence for %s, using fallback list", file_path.name)
        return None
    except Exception as e:
        logger.warning("Encoding detection failed for %s: %s", file_path.name, e)
        return None


def _read_file_with_fallback(file_path: Path) -> tuple[str, str, list[str]]:
    warnings: list[str] = []

    detected_encoding = _detect_encoding(file_path)

    encodings_to_try: list[str] = []
    if detected_encoding:
        encodings_to_try.append(detected_encoding)
    encodings_to_try.extend(e for e in FALLBACK_ENCODINGS if e != detected_encoding)

    for encoding in encodings_to_try:
        try:
            content = file_path.read_text(encoding=encoding)
            has_replacement = "\ufffd" in content

            if has_replacement and encoding != "latin-1":
                warnings.append(
                    f"Read with {encoding} but found replacement characters; content may be partially corrupted"
                )
                continue

            if not content.strip():
                return "", encoding, []

            return content, encoding, warnings

        except (UnicodeDecodeError, UnicodeError):
            continue
        except Exception as e:
            warnings.append(f"Failed to read with {encoding}: {e}")
            continue

    try:
        raw = file_path.read_bytes()
        content = raw.decode("latin-1")
        warnings.append("Fell back to latin-1 (byte-preserving); non-ASCII characters may be garbled")
        return content, "latin-1", warnings
    except Exception as e:
        logger.error("All encoding attempts failed for %s: %s", file_path, e)
        return "", "", [f"Unreadable file: {e}"]


def _is_binary_file(file_path: Path) -> bool:
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True

    name_lower = file_path.name.lower()
    if name_lower.endswith(".min.js") or name_lower.endswith(".min.css"):
        return True

    try:
        with open(file_path, "rb") as f:
            chunk = f.read(8192)
        if b"\x00" in chunk:
            return True
    except Exception:
        pass

    return False


def _safe_extract_zip(zip_path: str, root_dir: Path) -> list[str]:
    errors: list[str] = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.filename.startswith("/") or ".." in info.filename:
                    errors.append(f"Skipped unsafe path: {info.filename}")
                    continue
                try:
                    zf.extract(info, root_dir)
                except Exception as e:
                    errors.append(f"Failed to extract {info.filename}: {e}")
    except zipfile.BadZipFile as e:
        errors.append(f"Bad zip file: {e}")
        raise ValueError(f"Invalid zip file: {e}") from e

    return errors


def extract_project(zip_path: str, project_id: str) -> ExtractedProject:
    temp_dir = tempfile.mkdtemp(prefix=f"audit_{project_id}_")
    root_dir = Path(temp_dir)

    project = ExtractedProject(
        project_id=project_id,
        root_dir=root_dir,
        temp_dir=temp_dir,
    )

    extract_errors = _safe_extract_zip(zip_path, root_dir)
    project.read_errors.extend(extract_errors)

    extracted_dirs = list(root_dir.iterdir())
    if len(extracted_dirs) == 1 and extracted_dirs[0].is_dir():
        root_dir = extracted_dirs[0]
        project.root_dir = root_dir

    for file_path in sorted(root_dir.rglob("*")):
        if not file_path.is_file():
            continue

        if any(skip in file_path.parts for skip in SKIP_DIRS):
            continue

        rel_path = str(file_path.relative_to(root_dir))

        if _is_binary_file(file_path):
            project.skipped_files.append(rel_path)
            continue

        try:
            file_size = file_path.stat().st_size
            if file_size > MAX_FILE_SIZE_BYTES:
                project.skipped_files.append(f"{rel_path} (too large: {file_size} bytes)")
                continue
            if file_size == 0:
                continue
        except Exception:
            continue

        name_upper = file_path.name.upper()
        if any(name_upper.startswith(p) for p in LICENSE_FILE_PATTERNS):
            try:
                content, enc, warns = _read_file_with_fallback(file_path)
                if content.strip():
                    project.license_texts.append(content.strip())
                if warns:
                    project.read_errors.extend(warns)
            except Exception as e:
                project.read_errors.append(f"Failed to read license file {rel_path}: {e}")
            continue

        suffix = file_path.suffix.lower()
        if suffix not in CODE_EXTENSIONS:
            continue

        try:
            content, encoding, warnings = _read_file_with_fallback(file_path)

            if not content or not content.strip():
                if warnings:
                    project.read_errors.append(f"Empty content after reading {rel_path}: {'; '.join(warnings)}")
                continue

            language = EXT_TO_LANG.get(suffix, "unknown")

            code_file = CodeFile(
                path=rel_path,
                language=language,
                content=content,
                size_bytes=len(content.encode("utf-8", errors="replace")),
                encoding=encoding,
                read_warnings=warnings,
                original_path=str(file_path),
            )
            project.code_files.append(code_file)

            if warnings:
                logger.warning("Warnings for %s: %s", rel_path, "; ".join(warnings))

        except Exception as e:
            project.read_errors.append(f"Failed to process {rel_path}: {e}")
            logger.error("Failed to process %s: %s", rel_path, e)
            continue

    logger.info(
        "Project %s extracted: %d code files, %d skipped, %d errors",
        project_id, len(project.code_files),
        len(project.skipped_files), len(project.read_errors),
    )

    return project


def cleanup_project(project: ExtractedProject) -> None:
    if project.temp_dir:
        shutil.rmtree(project.temp_dir, ignore_errors=True)
