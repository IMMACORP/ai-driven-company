"""`rag_search_case_studies` + case study fetch ([04 § rag], [03 § Catalog]).

Vector (pgvector `search_case_study_chunks`) khi có embedding; nếu chưa embed
hoặc thiếu Bedrock → fallback fetch theo case_study_id / keyword rule (03).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.core.database import engine
from app.llm.embed import embed_text

# Quy tắc chọn Case Study theo pain keyword (03 § Quy tắc chọn)
_CS_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("CS-003", ("老舗", "fax", "ファックス", "見積", "紙", "アナログ", "手入力", "excel", "受注", "poc", "ノーリスク")),
    ("CS-004", ("物流", "wms", "tms", "倉庫", "現場", "si", "マルチエージェント", "サプライチェーン", "伝票")),
    ("CS-001", ("erp", "基幹", "saas", "サイロ", "転記", "システム連携", "生産計画", "売上管理")),
    ("CS-002", ("売上予測", "需要予測", "aws", "大手", "グループ", "クラウドai", "forecast")),
]


def pick_case_study(pain_points: list[Any], default: str = "CS-003") -> str:
    # Nguồn upstream (gBizINFO business_items) có thể lồng list → làm phẳng, tránh join nổ.
    def _flat(v: Any) -> str:
        if isinstance(v, (list, tuple)):
            return " ".join(_flat(x) for x in v)
        return str(v) if v else ""

    blob = " ".join(_flat(p) for p in pain_points).lower()
    for cs_id, kws in _CS_KEYWORDS:
        if any(kw in blob for kw in kws):
            return cs_id
    return default


async def get_case_study(cs_id: str) -> dict[str, Any] | None:
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    """
                    SELECT id, title_ja, hook_message, solution_summary, roi_metrics,
                           poc_hook, keigo_hook
                    FROM case_studies WHERE id = :id
                    """
                ),
                {"id": cs_id},
            )
        ).mappings().first()
    return dict(row) if row else None


async def rag_search_case_studies(
    *, query: str, pain_keywords: list[str] | None = None, top_k: int = 3, filter_case_study_id: str | None = None
) -> dict[str, Any]:
    """Trả {chunks:[{case_study_id, chunk_key, content, similarity}]}.

    Vector trước; rỗng/thiếu embedding → fallback fetch chunks theo CS id.
    """
    embedding = await embed_text(query)
    chunks: list[dict] = []

    if embedding is not None:
        vec = "[" + ",".join(str(x) for x in embedding) + "]"
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT * FROM search_case_study_chunks("
                        "CAST(:vec AS vector), :k, :f)"
                    ),
                    {"vec": vec, "k": top_k, "f": filter_case_study_id},
                )
            ).mappings().all()
        chunks = [
            {
                "case_study_id": r["case_study_id"],
                "chunk_key": r["chunk_key"],
                "content": r["content"],
                "similarity": float(r["similarity"]),
            }
            for r in rows
        ]

    if not chunks:
        # Fallback: chunks của CS được chỉ định / keyword
        cs_id = filter_case_study_id or pick_case_study(pain_keywords or [])
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        SELECT case_study_id, chunk_key, content FROM case_study_chunks
                        WHERE case_study_id = :id
                        ORDER BY chunk_key LIMIT :k
                        """
                    ),
                    {"id": cs_id, "k": top_k},
                )
            ).mappings().all()
        chunks = [
            {"case_study_id": r["case_study_id"], "chunk_key": r["chunk_key"], "content": r["content"], "similarity": None}
            for r in rows
        ]

    return {"chunks": chunks}
