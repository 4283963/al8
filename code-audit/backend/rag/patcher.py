import logging
import shutil
import difflib
from pathlib import Path
from datetime import datetime
from typing import Optional, Union

logger = logging.getLogger(__name__)


class PatchError(Exception):
    pass


class CodePatcher:
    def __init__(self, backup_dir: Union[str, Path]):
        self._backup_dir = Path(backup_dir)
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        self._active_backups: dict[str, Path] = {}

    def _read_file(self, file_path: Union[str, Path], encoding: str = "utf-8") -> tuple[str, str]:
        path = Path(file_path)
        if not path.is_file():
            raise PatchError(f"File not found: {path}")

        encodings_to_try = [encoding, "utf-8", "latin-1"]
        for enc in encodings_to_try:
            try:
                content = path.read_text(encoding=enc)
                return content, enc
            except (UnicodeDecodeError, UnicodeError):
                continue

        raise PatchError(f"Failed to read file: {path}")

    def _write_file(self, file_path: Union[str, Path], content: str, encoding: str) -> None:
        path = Path(file_path)
        path.write_text(content, encoding=encoding)

    def _backup_file(self, file_path: Union[str, Path]) -> Path:
        path = Path(file_path)
        if not path.is_file():
            raise PatchError(f"Cannot backup non-existent file: {path}")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup_path = self._backup_dir / f"{path.name}.{timestamp}.bak"
        shutil.copy2(path, backup_path)
        logger.info("Backed up %s -> %s", path, backup_path)

        self._active_backups[str(path)] = backup_path
        return backup_path

    def _normalize_lines(self, lines: list[str]) -> list[str]:
        return [line.rstrip() for line in lines]

    def _find_exact_match(
        self, file_lines: list[str], search_lines: list[str], start_line_hint: int = 0
    ) -> Optional[int]:
        norm_file = self._normalize_lines(file_lines)
        norm_search = self._normalize_lines(search_lines)

        if not norm_search:
            return None

        if start_line_hint > 0:
            start = max(0, start_line_hint - 1 - 3)
            end = min(len(norm_file), start_line_hint - 1 + len(norm_search) + 3)
            for i in range(start, end - len(norm_search) + 1):
                if norm_file[i:i + len(norm_search)] == norm_search:
                    logger.debug("Exact match found at line %d (hint: %d)", i + 1, start_line_hint)
                    return i

        for i in range(len(norm_file) - len(norm_search) + 1):
            if norm_file[i:i + len(norm_search)] == norm_search:
                logger.debug("Exact match found at line %d", i + 1)
                return i

        return None

    def _find_fuzzy_match(
        self, file_lines: list[str], search_lines: list[str], start_line_hint: int = 0
    ) -> Optional[int]:
        norm_file = self._normalize_lines(file_lines)
        norm_search = self._normalize_lines(search_lines)

        if not norm_search:
            return None

        search_text = "\n".join(norm_search)

        best_ratio = 0.0
        best_idx = None
        window = len(norm_search) + 5

        search_range = range(max(0, start_line_hint - 10), min(len(norm_file) - len(norm_search) + 1, start_line_hint + 10)) \
            if start_line_hint > 0 else range(len(norm_file) - len(norm_search) + 1)

        for i in search_range:
            end = min(i + window, len(norm_file))
            window_text = "\n".join(norm_file[i:end])
            ratio = difflib.SequenceMatcher(None, search_text, window_text).ratio()
            if ratio > best_ratio and ratio >= 0.85:
                best_ratio = ratio
                best_idx = i

        if best_idx is not None:
            logger.info("Fuzzy match found at line %d (ratio=%.2f)", best_idx + 1, best_ratio)

        return best_idx

    def apply_patch(
        self,
        file_path: str,
        original_code: str,
        fixed_code: str,
        start_line_hint: int = 0,
        create_backup: bool = True,
    ) -> dict:
        logger.info(
            "Applying patch to %s (hint: L%d)", file_path, start_line_hint
        )

        try:
            original_content, encoding = self._read_file(file_path)
        except PatchError as e:
            return {"success": False, "error": str(e)}

        file_lines = original_content.split("\n")
        original_lines = original_code.split("\n")
        fixed_lines = fixed_code.split("\n")

        match_idx = self._find_exact_match(file_lines, original_lines, start_line_hint)
        match_type = "exact"

        if match_idx is None:
            logger.warning("Exact match failed, trying fuzzy match...")
            match_idx = self._find_fuzzy_match(file_lines, original_lines, start_line_hint)
            match_type = "fuzzy"

        if match_idx is None:
            return {
                "success": False,
                "error": "Could not locate the original code segment in the file. "
                         "The file may have been modified since the initial analysis.",
            }

        actual_start = match_idx + 1
        actual_end = match_idx + len(original_lines)

        backup_path = None
        if create_backup:
            try:
                backup_path = self._backup_file(file_path)
            except Exception as e:
                logger.error("Backup failed, aborting patch: %s", e)
                return {"success": False, "error": f"Backup failed: {e}"}

        new_lines = file_lines[:match_idx] + fixed_lines + file_lines[match_idx + len(original_lines):]
        new_content = "\n".join(new_lines)

        try:
            self._write_file(file_path, new_content, encoding)
        except Exception as e:
            logger.error("Write failed: %s", e)
            if backup_path and backup_path.exists():
                shutil.copy2(backup_path, file_path)
                logger.info("Rolled back from backup: %s", backup_path)
            return {"success": False, "error": f"Write failed: {e}"}

        diff = list(difflib.unified_diff(
            original_lines,
            fixed_lines,
            fromfile="original",
            tofile="fixed",
            lineterm="",
        ))

        logger.info(
            "Patch applied successfully to %s: L%d-L%d -> L%d-L%d (%s match)",
            file_path,
            actual_start, actual_end,
            actual_start, match_idx + len(fixed_lines),
            match_type,
        )

        return {
            "success": True,
            "file_path": file_path,
            "backup_path": str(backup_path) if backup_path else None,
            "match_type": match_type,
            "original_start": actual_start,
            "original_end": actual_end,
            "fixed_start": actual_start,
            "fixed_end": match_idx + len(fixed_lines),
            "diff": diff,
            "encoding": encoding,
        }

    def rollback(self, file_path: str) -> dict:
        path_key = str(Path(file_path))
        backup_path = self._active_backups.get(path_key)

        if not backup_path or not Path(backup_path).exists():
            candidates = sorted(
                self._backup_dir.glob(f"{Path(file_path).name}.*.bak"),
                reverse=True,
            )
            if not candidates:
                return {"success": False, "error": "No backup found to rollback"}
            backup_path = candidates[0]

        try:
            original_content, encoding = self._read_file(file_path)
            file_lines = original_content.split("\n")
            backup_content, _ = self._read_file(str(backup_path), encoding)
            backup_lines = backup_content.split("\n")

            diff = list(difflib.unified_diff(
                file_lines,
                backup_lines,
                fromfile="current",
                tofile="backup",
                lineterm="",
            ))

            shutil.copy2(backup_path, file_path)
            logger.info("Rolled back %s from %s", file_path, backup_path)

            if path_key in self._active_backups:
                del self._active_backups[path_key]

            return {
                "success": True,
                "file_path": file_path,
                "backup_path": str(backup_path),
                "diff": diff,
            }
        except Exception as e:
            logger.error("Rollback failed: %s", e)
            return {"success": False, "error": f"Rollback failed: {e}"}
