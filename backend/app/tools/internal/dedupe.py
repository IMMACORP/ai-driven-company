"""`dedupe_leads` — entity resolution qua `lead_dedupe_index` ([11 §4], [09-sec]).

Khóa: (source_platform, raw_lead_id) UNIQUE + company_name_normalized. Candidate
trùng → bỏ; mới → ghi index, trả về để spawn workflow.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.core.database import engine
from app.tools.internal.normalize import normalize_company_name


class ScanSkipIndex:
    """Khóa của lead/công ty ĐÃ vào funnel — để sweep scan bỏ qua chúng.

    Không có nó, mỗi lần scan lại gom đúng `cap` công ty ĐẦU TIÊN của nguồn (cap đếm
    candidate thô), rồi `dedupe_leads` loại sạch vì đã có trong index → vĩnh viễn 0
    lead mới. Với nó, cap đếm lead MỚI: lần chạy sau quét tiếp phần chưa từng chạm.
    """

    def __init__(self, raw_ids: set[str], corp_numbers: set[str], company_names: set[str]) -> None:
        self._raw_ids = raw_ids
        self._corps = corp_numbers
        self._names = company_names

    def seen(self, cand: dict[str, Any]) -> bool:
        raw = str(cand.get("raw_lead_id") or "").strip()
        if raw and raw in self._raw_ids:
            return True
        corp = str(cand.get("corporate_number") or "").strip()
        if corp and corp in self._corps:
            return True
        name = normalize_company_name(cand.get("company_name") or "")
        return bool(name and name in self._names)

    def add(self, cand: dict[str, Any]) -> None:
        """Đánh dấu candidate vừa gom → chống trùng trong CÙNG lần scan (nhiều pref/seed
        có thể trả về cùng một công ty)."""
        raw = str(cand.get("raw_lead_id") or "").strip()
        if raw:
            self._raw_ids.add(raw)
        corp = str(cand.get("corporate_number") or "").strip()
        if corp:
            self._corps.add(corp)
        name = normalize_company_name(cand.get("company_name") or "")
        if name:
            self._names.add(name)


async def load_scan_skip_index(source_platform: str) -> ScanSkipIndex:
    """Nạp 1 lần khóa lead đã từng scan + công ty đã có, cho 1 lần sweep."""
    async with engine.connect() as conn:
        raw_rows = (
            await conn.execute(
                text(
                    """
                    SELECT raw_lead_id FROM lead_dedupe_index
                    WHERE source_platform = CAST(:src AS source_platform)
                    """
                ),
                {"src": source_platform},
            )
        ).all()
        comp_rows = (await conn.execute(text("SELECT corporate_number, company_name FROM companies"))).all()

    raw_ids = {str(r[0]).strip() for r in raw_rows if r[0]}
    corps = {str(c).strip() for c, _ in comp_rows if c}
    names = {n for n in (normalize_company_name(cn or "") for _, cn in comp_rows) if n}
    return ScanSkipIndex(raw_ids, corps, names)


async def dedupe_leads(
    candidates: list[dict[str, Any]], *, skip_existing_companies: bool = False
) -> dict[str, list]:
    """Trả {new_leads, duplicates}. CHỈ phân loại — KHÔNG ghi index.

    Ghi index là việc của `record_lead`, gọi khi lead đã có kết cục thật (spawn xong,
    hoặc bị prefilter loại). Nếu ghi sẵn ở đây, một crash giữa vòng spawn sẽ đánh dấu
    "đã scan" cho những lead chưa từng thành workflow → chúng bị bỏ qua vĩnh viễn ở
    các lần scan sau, im lặng, không lỗi.

    `skip_existing_companies=True` (dùng cho scan houjin/gBizINFO): loại luôn candidate
    mà công ty ĐÃ CÓ trong bảng `companies` — khớp theo 法人番号 hoặc tên đã chuẩn hóa —
    để scan không tạo lại công ty trùng. Excel giữ False (re-import cố ý cho trùng + hậu tố ngày).
    """
    new_leads: list[dict] = []
    duplicates: list[dict] = []
    # Không còn INSERT ngay trong vòng lặp → phải tự chặn trùng TRONG cùng batch.
    batch_seen: set[tuple[str, str]] = set()

    async with engine.connect() as conn:
        # Nạp 1 lần khóa nhận diện công ty đã có (P1 volume nhỏ → SELECT toàn bộ rẻ).
        existing_corps: set[str] = set()
        existing_names: set[str] = set()
        if skip_existing_companies:
            rows = (
                await conn.execute(text("SELECT corporate_number, company_name FROM companies"))
            ).all()
            for corp, cname in rows:
                if corp:
                    existing_corps.add(str(corp).strip())
                norm = normalize_company_name(cname or "")
                if norm:
                    existing_names.add(norm)

        for cand in candidates:
            source = cand.get("source_platform", "manual")
            raw_id = cand.get("raw_lead_id") or normalize_company_name(cand.get("company_name", "")) or "unknown"
            company = cand.get("company_name", "")

            # Chỉ coi là trùng khi khớp CHÍNH XÁC (source, raw_lead_id) — tức
            # re-import đúng lead đó. Trùng TÊN không còn bị loại ở đây: lead vẫn
            # được spawn, WorkflowService gắn hậu tố "(ngày update: yyyymmdd)" vào
            # tên hiển thị để phân biệt.
            existing = (
                await conn.execute(
                    text(
                        """
                        SELECT workflow_id FROM lead_dedupe_index
                        WHERE source_platform = CAST(:src AS source_platform) AND raw_lead_id = :raw
                        LIMIT 1
                        """
                    ),
                    {"src": source, "raw": raw_id},
                )
            ).first()

            if existing or (source, raw_id) in batch_seen:
                wid = str(existing[0]) if existing and existing[0] else None
                duplicates.append({"raw_lead_id": raw_id, "existing_workflow_id": wid})
                continue

            # Loại candidate mà công ty đã tồn tại trong `companies` (khớp 法人番号 hoặc tên chuẩn hóa).
            if skip_existing_companies:
                corp_no = str(cand.get("corporate_number") or "").strip()
                norm_name = normalize_company_name(company)
                if (corp_no and corp_no in existing_corps) or (norm_name and norm_name in existing_names):
                    duplicates.append({"raw_lead_id": raw_id, "reason": "already_in_companies"})
                    continue

            batch_seen.add((source, raw_id))
            new_leads.append({**cand, "raw_lead_id": raw_id})

    return {"new_leads": new_leads, "duplicates": duplicates}


async def record_lead(
    source_platform: str, raw_lead_id: str, company_name: str, workflow_id: str | None = None
) -> None:
    """Ghi lead vào index — gọi khi lead đã có KẾT CỤC (spawn xong / bị prefilter loại).

    `workflow_id=None` = đã xét và loại (lần scan sau bỏ qua, khỏi xét lại). Lead chết
    giữa chừng vì lỗi thì KHÔNG đi qua đây → không vào index → lần scan sau tự thử lại.
    """
    async with engine.begin() as conn:
        await conn.execute(
            text(
                """
                INSERT INTO lead_dedupe_index (source_platform, raw_lead_id, company_name, workflow_id)
                VALUES (CAST(:src AS source_platform), :raw, :company, CAST(:wid AS uuid))
                ON CONFLICT (source_platform, raw_lead_id) DO UPDATE
                    SET workflow_id = COALESCE(EXCLUDED.workflow_id, lead_dedupe_index.workflow_id)
                """
            ),
            {"src": source_platform, "raw": raw_lead_id, "company": company_name, "wid": workflow_id},
        )
