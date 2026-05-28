import logging
from sentence_transformers import SentenceTransformer

from ..config import settings

logger = logging.getLogger(__name__)

_PLACEHOLDER_TEXT = "[empty content]"


class Embedder:
    def __init__(self, model_name: str | None = None, device: str | None = None):
        model_name = model_name or settings.embedding_model
        device = device or settings.embedding_device
        self._model = SentenceTransformer(model_name, device=device)

    def _clean_text(self, text: str) -> str:
        cleaned = text.strip()
        if not cleaned:
            return _PLACEHOLDER_TEXT
        if any(ord(c) < 32 and c not in "\n\r\t" for c in cleaned):
            cleaned = "".join(c if ord(c) >= 32 or c in "\n\r\t" else " " for c in cleaned)
        return cleaned

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        cleaned_texts = [self._clean_text(t) for t in texts]

        try:
            embeddings = self._model.encode(
                cleaned_texts,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
            return embeddings.tolist()
        except Exception as e:
            logger.error("Full batch embedding failed (%d texts): %s", len(texts), e)

            results: list[list[float] | None] = []
            for text in cleaned_texts:
                try:
                    emb = self._model.encode(
                        [text],
                        show_progress_bar=False,
                        normalize_embeddings=True,
                    )
                    results.append(emb.tolist()[0])
                except Exception as inner_e:
                    logger.error("Single text embedding failed: %s", inner_e)
                    dim = self._model.get_sentence_embedding_dimension()
                    results.append([0.0] * dim)

            final = []
            for r in results:
                if r is not None:
                    final.append(r)
                else:
                    dim = self._model.get_sentence_embedding_dimension()
                    final.append([0.0] * dim)
            return final

    def embed_query(self, query: str) -> list[float]:
        cleaned = self._clean_text(query)
        try:
            embedding = self._model.encode(
                [cleaned],
                show_progress_bar=False,
                normalize_embeddings=True,
            )
            return embedding.tolist()[0]
        except Exception as e:
            logger.error("Query embedding failed: %s", e)
            dim = self._model.get_sentence_embedding_dimension()
            return [0.0] * dim

    @property
    def dimension(self) -> int:
        return self._model.get_sentence_embedding_dimension()
