"""健康检查接口。"""

import logging

from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_engine

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", summary="健康检查")
def health_check() -> dict[str, str]:
    """检查应用、配置与数据库连通性。"""
    settings = get_settings()
    database_status = "ok"
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.exception("数据库连通性检查失败")
        database_status = "error"

    return {
        "status": "ok" if database_status == "ok" else "degraded",
        "app": settings.app_name,
        "env": settings.app_env,
        "llm_provider": settings.llm_provider,
        "database": database_status,
    }
