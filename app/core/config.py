"""应用配置：统一从环境变量与项目根目录 .env 读取。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录：当前文件位于 app/core/config.py
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """全部可配置项；环境变量优先级高于 .env。"""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "finance-audit"
    app_env: str = "dev"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_base_url: str = "http://127.0.0.1:8000"

    # 数据库：默认本地 SQLite，部署时切换为 MySQL
    database_url: str = "sqlite:///./data/runtime/dev.db"

    # LLM：默认 Mock，无需密钥
    llm_provider: str = "mock"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2

    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 10

    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_cache_dir: str = "./data/models"
    chroma_persist_dir: str = "./data/chroma"
    policies_dir: str = "./data/policies"
    rag_top_k: int = 4
    rag_min_score: float = 0.35


def resolve_project_path(value: str) -> Path:
    """将相对路径解析到项目根目录下的绝对路径。"""
    path = Path(value)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path.resolve()


@lru_cache
def get_settings() -> Settings:
    """返回缓存的配置单例。"""
    return Settings()
