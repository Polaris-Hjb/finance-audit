"""FastAPI 应用入口。"""

from fastapi import FastAPI

from app.api.dashboard import router as dashboard_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.rag import router as rag_router
from app.api.reviews import router as reviews_router
from app.api.rules import router as rules_router
from app.api.workflows import router as workflows_router
from app.core.logging import setup_logging


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    setup_logging()
    app = FastAPI(
        title="企业财务单据智能审核与制度问答系统",
        description="财务单据解析、结构化抽取、规则审核、人工复核、工作流与制度问答",
        version="0.7.0",
    )
    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(rules_router)
    app.include_router(rag_router)
    app.include_router(workflows_router)
    app.include_router(reviews_router)
    app.include_router(dashboard_router)
    return app


app = create_app()
