from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    app_name: str = "Code Security Audit Assistant"
    debug: bool = True

    upload_dir: Path = Path("./uploads")
    max_upload_size_mb: int = 100

    chroma_persist_dir: Path = Path("./chroma_db")
    chroma_collection_name: str = "code_chunks"

    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_device: str = "cpu"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3"

    chunk_max_tokens: int = 1500
    chunk_overlap_tokens: int = 200

    retrieval_top_k: int = 8

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    class Config:
        env_file = ".env"
        env_prefix = "AUDIT_"


settings = Settings()
