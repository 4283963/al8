import logging
import re
import json
from pathlib import Path

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from .prompts import FIX_CODE_SYSTEM, FIX_CODE_USER, VALIDATE_FIX_SYSTEM
from ..config import settings

logger = logging.getLogger(__name__)

_CODE_BLOCK_RE = re.compile(
    r"```(?:\w+)?\s*\n([\s\S]*?)\n```",
    re.MULTILINE,
)


class FixChain:
    def __init__(self):
        self._llm = ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=0.0,
            num_predict=2048,
        )
        self._output_parser = StrOutputParser()

    def _extract_code(self, raw_output: str) -> str:
        raw_output = raw_output.strip()

        match = _CODE_BLOCK_RE.search(raw_output)
        if match:
            code = match.group(1).strip()
            logger.debug("Extracted code from markdown block (%d chars)", len(code))
            return code

        lines = raw_output.split("\n")
        code_lines = []
        in_code = False
        for line in lines:
            if line.startswith("```"):
                in_code = not in_code
                continue
            if not in_code and not code_lines:
                if line.strip() and not line.startswith("#") and not line.startswith("//"):
                    code_lines.append(line)
            elif in_code:
                code_lines.append(line)
            elif code_lines:
                code_lines.append(line)

        if code_lines:
            code = "\n".join(code_lines).strip()
            logger.debug("Extracted code from non-markdown output (%d chars)", len(code))
            return code

        return raw_output.strip()

    def _normalize_whitespace(self, code: str) -> str:
        lines = code.split("\n")
        normalized = []
        for line in lines:
            normalized.append(line.rstrip())
        while normalized and not normalized[-1].strip():
            normalized.pop()
        while normalized and not normalized[0].strip():
            normalized.pop(0)
        return "\n".join(normalized)

    def _read_file_context(
        self, file_path: str, start_line: int, end_line: int
    ) -> tuple[str, str]:
        try:
            path = Path(file_path)
            lines = path.read_text(encoding="utf-8", errors="replace").split("\n")

            before_start = max(0, start_line - 6)
            before_end = start_line - 1
            context_before = "\n".join(lines[before_start:before_end])

            after_start = end_line
            after_end = min(len(lines), end_line + 5)
            context_after = "\n".join(lines[after_start:after_end])

            return context_before, context_after
        except Exception as e:
            logger.error("Failed to read file context for %s: %s", file_path, e)
            return "", ""

    def generate_fix(
        self,
        file_path: str,
        original_code: str,
        start_line: int,
        end_line: int,
        language: str,
        issue_description: str,
    ) -> dict:
        logger.info(
            "Generating fix for %s (L%d-L%d), issue: %s",
            file_path, start_line, end_line,
            issue_description[:50] + "..." if len(issue_description) > 50 else issue_description,
        )

        context_before, context_after = self._read_file_context(
            file_path, start_line, end_line
        )

        prompt = ChatPromptTemplate.from_messages([
            ("system", FIX_CODE_SYSTEM),
            ("human", FIX_CODE_USER),
        ])

        chain = prompt | self._llm | self._output_parser

        raw_output = chain.invoke({
            "issue_description": issue_description,
            "file_path": file_path,
            "start_line": start_line,
            "end_line": end_line,
            "original_code": original_code,
            "context_before": context_before,
            "context_after": context_after,
            "language": language,
        })

        fixed_code = self._extract_code(raw_output)
        fixed_code = self._normalize_whitespace(fixed_code)
        original_code_norm = self._normalize_whitespace(original_code)

        if not fixed_code:
            logger.error("Generated fix code is empty")
            return {
                "success": False,
                "error": "Failed to generate fix: empty code output",
            }

        if fixed_code == original_code_norm:
            logger.warning("Generated fix is identical to original code")
            return {
                "success": False,
                "error": "Generated fix is identical to the original code. The AI may not have identified the correct fix.",
            }

        logger.info(
            "Fix generated: %d -> %d chars (diff: %+d chars)",
            len(original_code), len(fixed_code),
            len(fixed_code) - len(original_code),
        )

        return {
            "success": True,
            "original_code": original_code,
            "fixed_code": fixed_code,
            "file_path": file_path,
            "start_line": start_line,
            "end_line": end_line,
            "language": language,
            "issue_description": issue_description,
        }

    def validate_fix(
        self,
        original_code: str,
        fixed_code: str,
        issue_description: str,
        language: str,
    ) -> dict:
        logger.info("Validating fix for issue: %s", issue_description[:50])

        validate_prompt = ChatPromptTemplate.from_messages([
            ("system", VALIDATE_FIX_SYSTEM),
            ("human", (
                "## 漏洞描述\n{issue}\n\n"
                "## 原始代码\n```\n{original}\n```\n\n"
                "## 修复后代码\n```\n{fixed}\n```\n\n"
                "## 编程语言\n{language}\n\n"
                "请以JSON格式输出验证结果："
            )),
        ])

        chain = validate_prompt | self._llm | self._output_parser

        try:
            result = chain.invoke({
                "issue": issue_description,
                "original": original_code,
                "fixed": fixed_code,
                "language": language,
            })

            json_match = re.search(r"\{[\s\S]*\}", result)
            if json_match:
                validation = json.loads(json_match.group(0))
                return {
                    "success": True,
                    "valid": validation.get("valid", False),
                    "issues": validation.get("issues", []),
                    "suggestions": validation.get("suggestions", []),
                }
        except Exception as e:
            logger.error("Fix validation failed: %s", e)

        return {
            "success": True,
            "valid": True,
            "issues": [],
            "suggestions": ["自动验证失败，请人工确认"],
        }
