"""Application settings — loaded from environment / .env (pydantic-settings).

Mirror các biến trong `.env.example` ([07-deployment.md]). Chỉ khai báo field
thực sự dùng ở backend; biến chỉ dành cho FE/MCP/cron có thể bỏ qua nhờ
`extra="ignore"`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root = .../<repo>/backend/app/core/config.py → parents[3]. Resolve env files
# tuyệt đối để load đúng dù chạy từ backend/ hay repo root (cwd-independent).
# Trong Docker biến được inject qua env_file của compose nên file thiếu cũng không sao.
_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_ROOT / ".env.local", _ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── App ──
    app_env: str = "local"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000"
    graph_phase: int = 1

    # ── Database ──
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/ai_revenue"

    # ── AWS Bedrock ──
    aws_region: str = "ap-northeast-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    bedrock_model_opus: str = "anthropic.claude-opus-4-8"
    bedrock_model_sonnet: str = "anthropic.claude-sonnet-4-6"
    bedrock_model_haiku: str = "anthropic.claude-haiku-4-5"
    bedrock_embed_model_id: str = "amazon.titan-embed-text-v2:0"
    bedrock_use_batch: bool = True
    bedrock_use_prompt_cache: bool = True
    bedrock_adaptive_thinking: bool = False  # khởi động; Console override qua /dashboard/runtime-settings (assistant)

    # ── MCP servers (stdio child) ──
    mcp_japan_corp_command: str = "python /app/mcp-servers/japan-corp-api/server.py"
    mcp_scraper_command: str = "python /app/mcp-servers/scraper/server.py"
    scraper_user_agent: str = "SampleCo-RevenueBot/1.0 (+https://sample.example.com)"

    # ── Lead sources (P1 free) ──
    houjin_info_base: str = "https://www.houjin.info/search/"
    houjin_rate_limit_rpm: int = 20
    houjin_pref_priority: str = "愛知県,東京都,岐阜県"
    gbizinfo_api_token: str | None = None
    search_api_key: str | None = None
    google_cse_id: str | None = None
    tavily_api_key: str | None = None       # Tavily search (ưu tiên hơn CSE cho điều tra)
    # False (vd nhánh demo) → điều tra KHÔNG gọi web search (Tavily/CSE/DDG) & FE ẩn quota.
    web_search_enabled: bool = True
    # Trần số công ty xử lý trong MỖI lần scan (houjin/gbizinfo/excel). Mặc định 100;
    # nhánh demo đặt SCAN_MAX_COMPANIES=5 (xem .env.demo) để chạy nhanh, nhẹ quota.
    scan_max_companies: int = 100
    excel_leads_path: str | None = None

    # ── Internal jobs ──
    internal_job_key: str | None = None

    # ── Outbound / Keigo sender ──
    sender_legal_name: str = "サンプル合同会社"
    sender_name: str | None = None
    public_base_url: str = "http://localhost:8000"  # opt-out link gốc

    # ── Titan Email (SMTP gửi / IMAP nhận) ──
    smtp_host: str = "smtp.titan.email"
    smtp_port: int = 465
    imap_host: str = "imap.titan.email"
    imap_port: int = 993
    # Thư mục IMAP để lưu bản sao mail đã gửi (SMTP không tự lưu vào Sent).
    # Tuỳ nhà cung cấp: "Sent" / "Sent Items" / "INBOX.Sent". Trống → không lưu.
    imap_sent_folder: str = "Sent"
    titan_email: str | None = None
    titan_password: str | None = None
    outbound_from_email: str | None = None
    # Cc mọi mail outbound về địa chỉ này (lưu vết / giám sát). Nhiều địa chỉ ngăn
    # cách bằng dấu phẩy. Bỏ trống → không Cc. Cc HIỂN THỊ ở header người nhận.
    outbound_cc_email: str | None = None
    # False (mặc định) → bắt buộc TITAN_* để gửi; True chỉ cho dev/test không có mailbox
    smtp_allow_mock: bool = False
    # Inbox nhận mail demo (UI approve → outbound). Chấp nhận cả tên env cũ NEXT_PUBLIC_*
    demo_contact_email: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DEMO_CONTACT_EMAIL", "NEXT_PUBLIC_DEMO_CONTACT_EMAIL"),
    )
    # True → MỌI mail outbound bị ép gửi về demo_contact_email (chế độ demo an toàn,
    # không lỡ gửi khách thật). False (mặc định) → gửi về địa chỉ đã đăng ký.
    demo_force_contact_email: bool = False

    # ── Compliance / engagement ──
    send_batch_limit: int = 50
    sender_legal_footer: str | None = None

    # ── Autonomy / Critic Gate (08-trust-and-autonomy) ──
    autonomy_tau_auto: float | None = None          # ngưỡng confidence auto-send (default 0.85)
    autonomy_trust_min_samples: int | None = None   # mẫu tối thiểu trước khi nới tự chủ (default 20)
    autonomy_audit_sample_pct: float | None = None  # % auto-send lấy mẫu audit (default 0.1)

    # ── Observability ──
    annual_budget_man: int = 100
    daily_budget_jpy: int | None = None
    lead_cost_cap_jpy: int | None = None

    # ── Storage ──
    storage_backend: str = "local"
    s3_bucket: str | None = None

    # ── Auth (login) ──
    auth_secret: str | None = None      # HMAC ký session cookie; None → dùng default demo
    session_ttl_hours: int = 12

    @field_validator(
        "daily_budget_jpy",
        "lead_cost_cap_jpy",
        "aws_access_key_id",
        "aws_secret_access_key",
        "internal_job_key",
        "sender_legal_footer",
        "s3_bucket",
        "gbizinfo_api_token",
        "search_api_key",
        "google_cse_id",
        "tavily_api_key",
        "excel_leads_path",
        "sender_name",
        "titan_email",
        "titan_password",
        "outbound_from_email",
        "demo_contact_email",
        "auth_secret",
        "autonomy_tau_auto",
        "autonomy_trust_min_samples",
        "autonomy_audit_sample_pct",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, v):
        """Env var rỗng (`KEY=`) → None thay vì ép kiểu lỗi/giữ chuỗi rỗng."""
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @property
    def resolved_sender_name(self) -> str:
        """Tên người gửi hiển thị — SENDER_NAME env, fallback tên pháp nhân."""
        return (self.sender_name or self.sender_legal_name).strip()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def checkpointer_dsn(self) -> str:
        """DSN cho LangGraph AsyncPostgresSaver (psycopg) — bỏ driver +asyncpg."""
        return self.database_url.replace("+asyncpg", "")

    @property
    def resolved_excel_leads_path(self) -> str:
        """Đường dẫn Excel import — EXCEL_LEADS_PATH env, fallback file mẫu repo.

        Dò `schemas/ListLeadExcel.xlsx` theo từng thư mục cha của file này để
        chạy đúng ở cả layout local (<repo>/schemas) lẫn Docker (/app/schemas —
        Dockerfile chỉ COPY backend/app nên độ sâu khác, _ROOT không còn đúng).
        """
        if self.excel_leads_path:
            return self.excel_leads_path
        return self._resolve_schema_file("ListLeadExcel.xlsx")

    @property
    def resolved_excel_template_path(self) -> str:
        """File mẫu để user tải về điền input (schemas/ImputTemplate.xlsx).

        Khác `resolved_excel_leads_path` (file demo có sẵn data): đây là template
        rỗng/mẫu để người dùng điền lead của họ rồi upload lại.
        """
        return self._resolve_schema_file("ImputTemplate.xlsx")

    @staticmethod
    def _resolve_schema_file(name: str) -> str:
        """Dò `schemas/<name>` theo từng thư mục cha để chạy đúng ở cả local lẫn Docker."""
        rel = Path("schemas") / name
        for base in Path(__file__).resolve().parents:
            candidate = base / rel
            if candidate.is_file():
                return str(candidate)
        return str(_ROOT / rel)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def _export_aws_creds() -> None:
    """Đẩy AWS creds từ settings (.env.local) sang os.environ cho boto3.

    boto3 dùng default credential chain (đọc os.environ/~/.aws/IAM role), KHÔNG
    đọc pydantic settings. Local dev creds nằm trong .env.local → settings, nên
    phải export để mọi `boto3.client(...)` (Bedrock ping/invoke/embed) xác thực
    được. Chỉ set khi có & chưa tồn tại trong env thật (prod giữ IAM role/env).
    """
    import os

    if settings.aws_access_key_id and not os.environ.get("AWS_ACCESS_KEY_ID"):
        os.environ["AWS_ACCESS_KEY_ID"] = settings.aws_access_key_id
    if settings.aws_secret_access_key and not os.environ.get("AWS_SECRET_ACCESS_KEY"):
        os.environ["AWS_SECRET_ACCESS_KEY"] = settings.aws_secret_access_key
    os.environ.setdefault("AWS_DEFAULT_REGION", settings.aws_region)


_export_aws_creds()
