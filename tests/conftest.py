"""pytest 公共配置：在导入应用前设置测试环境变量，并提供隔离的数据库与客户端夹具。"""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("APP_NAME", "finance-audit")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("LLM_PROVIDER", "mock")


@pytest.fixture()
def test_settings(tmp_path: Path):
    """测试配置：上传目录指向临时目录，大小上限设为 1 MB。"""
    from app.core.config import get_settings

    return get_settings().model_copy(
        update={"upload_dir": str(tmp_path / "uploads"), "max_upload_mb": 1}
    )


@pytest.fixture()
def db_engine(tmp_path: Path):
    """每个测试独立的 SQLite 文件库，测试结束后释放连接。"""
    from app.db.base import Base
    import app.models  # noqa: F401  确保模型注册到 metadata

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def api_client(db_engine, test_settings):
    """覆盖数据库会话与配置的 TestClient，避免污染开发数据库和上传目录。"""
    from app.core.config import get_settings
    from app.db.session import get_db
    from app.main import app

    testing_session = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
