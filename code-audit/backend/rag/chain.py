from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough, RunnableLambda
from typing import AsyncIterator

from .vectorstore import VectorStore
from .prompts import SECURITY_AUDIT_SYSTEM, SECURITY_AUDIT_USER, FOLLOW_UP_SYSTEM, FOLLOW_UP_USER
from ..config import settings


def _format_context(hits: list[dict]) -> str:
    parts = []
    for hit in hits:
        loc = f"{hit['file_path']}#L{hit['start_line']}-L{hit['end_line']}"
        parts.append(f"--- {loc} ({hit['language']}, {hit['chunk_type']}: {hit['name']}) ---\n{hit['content']}")
    return "\n\n".join(parts)


class AuditChain:
    def __init__(self, vector_store: VectorStore | None = None):
        self._vs = vector_store or VectorStore()
        self._llm = ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=0.1,
            num_predict=2048,
        )
        self._output_parser = StrOutputParser()

    def _retrieve(self, query: str, project_id: str) -> list[dict]:
        return self._vs.search(query, project_id, top_k=settings.retrieval_top_k)

    def audit(self, question: str, project_id: str) -> dict:
        hits = self._retrieve(question, project_id)
        context = _format_context(hits)

        prompt = ChatPromptTemplate.from_messages([
            ("system", SECURITY_AUDIT_SYSTEM),
            ("human", SECURITY_AUDIT_USER),
        ])

        chain = prompt | self._llm | self._output_parser

        answer = chain.invoke({
            "context": context,
            "question": question,
        })

        return {
            "answer": answer,
            "sources": hits,
            "project_id": project_id,
        }

    async def audit_stream(self, question: str, project_id: str) -> AsyncIterator[str]:
        hits = self._retrieve(question, project_id)
        context = _format_context(hits)

        prompt = ChatPromptTemplate.from_messages([
            ("system", SECURITY_AUDIT_SYSTEM),
            ("human", SECURITY_AUDIT_USER),
        ])

        chain = prompt | self._llm | self._output_parser

        async for chunk in chain.astream({
            "context": context,
            "question": question,
        }):
            yield f"data: {chunk}\n\n"

        sources_json = "\n".join(
            f"[{h['file_path']}#L{h['start_line']}-L{h['end_line']}]"
            for h in hits
        )
        yield f"data: __SOURCES__{sources_json}\n\n"
        yield "data: [DONE]\n\n"

    def follow_up(self, question: str, project_id: str) -> dict:
        hits = self._retrieve(question, project_id)
        context = _format_context(hits)

        prompt = ChatPromptTemplate.from_messages([
            ("system", FOLLOW_UP_SYSTEM),
            ("human", FOLLOW_UP_USER),
        ])

        chain = prompt | self._llm | self._output_parser

        answer = chain.invoke({
            "context": context,
            "question": question,
        })

        return {
            "answer": answer,
            "sources": hits,
            "project_id": project_id,
        }

    async def follow_up_stream(self, question: str, project_id: str) -> AsyncIterator[str]:
        hits = self._retrieve(question, project_id)
        context = _format_context(hits)

        prompt = ChatPromptTemplate.from_messages([
            ("system", FOLLOW_UP_SYSTEM),
            ("human", FOLLOW_UP_USER),
        ])

        chain = prompt | self._llm | self._output_parser

        async for chunk in chain.astream({
            "context": context,
            "question": question,
        }):
            yield f"data: {chunk}\n\n"

        yield "data: [DONE]\n\n"
