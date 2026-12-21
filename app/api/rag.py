"""财务制度 RAG 问答接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.qa import QaLog
from app.rag.service import (
    RagAnswer,
    RagAnswerError,
    RagIndexError,
    RagNotReadyError,
    RagService,
    ReindexResult,
    get_rag_service,
)
from app.schemas.rag import RagAnswerRead, RagAskRequest, RagReindexRead

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.post("/ask", response_model=RagAnswerRead, summary="财务制度问答")
def ask_question(
    payload: RagAskRequest,
    service: RagService = Depends(get_rag_service),
    db: Session = Depends(get_db),
) -> RagAnswer:
    """基于本地制度向量库回答，并返回引用来源；无依据时拒答，同时记录问答日志。"""
    try:
        result = service.ask(payload.question, top_k=payload.top_k)
    except RagNotReadyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RagIndexError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except RagAnswerError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db.add(
        QaLog(
            question=result.question,
            answer=result.answer,
            refused=result.refused,
            top_score=result.top_score,
            retrieved_count=result.retrieved_count,
            citation_count=len(result.citations),
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms,
            attempts=result.attempts,
        )
    )
    db.commit()
    return result


@router.post("/reindex", response_model=RagReindexRead, summary="重建制度向量索引")
def reindex_policies(service: RagService = Depends(get_rag_service)) -> ReindexResult:
    """重新读取 data/policies 下的制度文档并重建 Chroma 向量库。"""
    try:
        return service.reindex()
    except RagNotReadyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RagIndexError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
