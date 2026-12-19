"""数据库引擎与会话管理：通过 DATABASE_URL 在 SQLite 与 MySQL 间切换。"""

from collections.abc import Generator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BASE_DIR, get_settings


def resolve_database_url(url: str) -> str:
    """将相对路径的 SQLite URL 转为项目根目录下的绝对路径，并确保数据库目录存在。"""
    prefix = "sqlite:///"
    if url.startswith(prefix) and url != "sqlite:///:memory:":
        db_path = Path(url[len(prefix):])
        if not db_path.is_absolute():
            db_path = (BASE_DIR / db_path).resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path.as_posix()}"
    return url


@lru_cache
def get_engine() -> Engine:
    """创建并缓存数据库引擎。"""
    url = resolve_database_url(get_settings().database_url)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def get_session_factory() -> sessionmaker[Session]:
    """创建绑定当前引擎的会话工厂。"""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：每个请求使用独立数据库会话。"""
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()
