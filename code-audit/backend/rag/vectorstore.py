import logging
from pathlib import Path
from typing import Optional
import chromadb
from chromadb.config import Settings as ChromaSettings

from .chunker import CodeChunk
from .embedder import Embedder
from ..config import settings

logger = logging.getLogger(__name__)


class VectorStore:
    def __init__(self, embedder: Embedder | None = None):
        self._embedder = embedder or Embedder()
        persist_dir = str(settings.chroma_persist_dir)

        self._client = chromadb.Client(ChromaSettings(
            chroma_db_impl="duckdb+parquet",
            persist_directory=persist_dir,
            anonymized_telemetry=False,
        ))

        self._collection = self._client.get_or_create_collection(
            name=settings.chroma_collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _embed_batch_safe(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return None

        try:
            embeddings = self._embedder.embed_texts(texts)
            if len(embeddings) != len(texts):
                logger.error(
                    "Embedding count mismatch: got %d for %d texts",
                    len(embeddings), len(texts),
                )
                return None
            return embeddings
        except Exception as e:
            logger.error("Batch embedding failed (%d texts): %s", len(texts), e)
            return None

    def _add_single_chunk(self, chunk: CodeChunk) -> bool:
        try:
            embeddings = self._embed_batch_safe([chunk.content])
            if embeddings is None:
                logger.warning("Skipping chunk %s: embedding failed", chunk.chunk_id)
                return False

            self._collection.add(
                ids=[chunk.chunk_id],
                embeddings=embeddings,
                metadatas=[{
                    "project_id": chunk.project_id,
                    "file_path": chunk.file_path,
                    "language": chunk.language,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "chunk_type": chunk.chunk_type,
                    "name": chunk.name,
                }],
                documents=[chunk.content],
            )
            return True
        except Exception as e:
            logger.error("Failed to add chunk %s: %s", chunk.chunk_id, e)
            return False

    def add_chunks(self, chunks: list[CodeChunk]) -> int:
        if not chunks:
            return 0

        batch_size = 50
        added = 0
        failed = 0

        for i in range(0, len(chunks), batch_size):
            batch = chunks[i:i + batch_size]

            valid_batch: list[CodeChunk] = []
            for c in batch:
                if not c.content or not c.content.strip():
                    logger.debug("Skipping empty chunk: %s", c.chunk_id)
                    failed += 1
                    continue
                valid_batch.append(c)

            if not valid_batch:
                continue

            texts = [c.content for c in valid_batch]
            embeddings = self._embed_batch_safe(texts)

            if embeddings is None:
                logger.warning(
                    "Batch embedding failed for %d chunks, falling back to single-chunk mode",
                    len(valid_batch),
                )
                for c in valid_batch:
                    if self._add_single_chunk(c):
                        added += 1
                    else:
                        failed += 1
                continue

            ids = []
            metadatas = []
            documents = []
            for j, c in enumerate(valid_batch):
                if embeddings[j] is None or len(embeddings[j]) == 0:
                    logger.warning("Empty embedding for chunk %s, skipping", c.chunk_id)
                    failed += 1
                    continue

                ids.append(c.chunk_id)
                metadatas.append({
                    "project_id": c.project_id,
                    "file_path": c.file_path,
                    "language": c.language,
                    "start_line": c.start_line,
                    "end_line": c.end_line,
                    "chunk_type": c.chunk_type,
                    "name": c.name,
                })
                documents.append(c.content)

            if not ids:
                continue

            try:
                self._collection.add(
                    ids=ids,
                    embeddings=[e for e in embeddings[:len(ids)]],
                    metadatas=metadatas,
                    documents=documents,
                )
                added += len(ids)
            except Exception as e:
                logger.error(
                    "ChromaDB batch add failed (%d chunks): %s — falling back to single",
                    len(ids), e,
                )
                for c in valid_batch:
                    if self._add_single_chunk(c):
                        added += 1
                    else:
                        failed += 1

        try:
            self._client.persist()
        except Exception as e:
            logger.error("ChromaDB persist failed: %s", e)

        if failed > 0:
            logger.warning(
                "add_chunks completed: %d added, %d failed out of %d total",
                added, failed, len(chunks),
            )

        return added

    def search(self, query: str, project_id: str, top_k: int | None = None) -> list[dict]:
        top_k = top_k or settings.retrieval_top_k
        try:
            query_embedding = self._embedder.embed_query(query)
        except Exception as e:
            logger.error("Query embedding failed: %s", e)
            return []

        try:
            results = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where={"project_id": project_id},
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            logger.error("ChromaDB search failed: %s", e)
            return []

        hits = []
        if not results["ids"] or not results["ids"][0]:
            return hits

        for i, chunk_id in enumerate(results["ids"][0]):
            doc = results["documents"][0][i] if results["documents"] else ""
            meta = results["metadatas"][0][i] if results["metadatas"] else {}
            dist = results["distances"][0][i] if results["distances"] else 0.0

            hits.append({
                "chunk_id": chunk_id,
                "content": doc,
                "file_path": meta.get("file_path", ""),
                "language": meta.get("language", ""),
                "start_line": meta.get("start_line", 0),
                "end_line": meta.get("end_line", 0),
                "chunk_type": meta.get("chunk_type", ""),
                "name": meta.get("name", ""),
                "score": 1.0 - dist,
            })

        return hits

    def delete_project(self, project_id: str) -> int:
        try:
            results = self._collection.get(
                where={"project_id": project_id},
                include=[],
            )
            ids = results.get("ids", [])
            if ids:
                self._collection.delete(ids=ids)
                self._client.persist()
            return len(ids)
        except Exception as e:
            logger.error("Failed to delete project %s: %s", project_id, e)
            return 0

    def get_project_chunk_count(self, project_id: str) -> int:
        try:
            results = self._collection.get(
                where={"project_id": project_id},
                include=[],
            )
            return len(results.get("ids", []))
        except Exception as e:
            logger.error("Failed to get chunk count for %s: %s", project_id, e)
            return 0
