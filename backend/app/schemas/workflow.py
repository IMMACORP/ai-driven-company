"""Pydantic schemas cho Workflows API — mirror 06-agent-api-contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SourcePlatform = Literal["houjin", "excel", "proni", "saleshub", "linkedin", "web", "manual"]
LeadTemperature = Literal["cold", "warm", "hot"]
CaseStudyId = Literal["CS-001", "CS-002", "CS-003", "CS-004"]


class Discovery(BaseModel):
    source_platform: SourcePlatform = "manual"
    raw_lead_id: str = "MANUAL-001"
    company_name: str
    corporate_number: str | None = None
    name_normalized: str | None = None
    directory_url: str | None = None
    homepage_url: str | None = None
    contact_channel: str | None = None  # email | form | none
    contact_email: str | None = None
    contact_name: str | None = None  # 担当者名 (Excel cột contact) — hiển thị ở màn duyệt
    posted_need: str | None = None
    pain_points_raw: list[str] = Field(default_factory=list)
    discovered_at: str | None = None
    lead_temperature: LeadTemperature = "warm"
    # Tín hiệu intake từ nguồn (Excel: lấy thẳng từ cột). Profiler ưu tiên khi có.
    industry: str | None = None
    budget: str | None = None
    timing: str | None = None
    employee_count: int | None = None


class Profile(BaseModel):
    employee_count: int | None = None
    industry: str = "不明"
    tech_stack: list[str] = Field(default_factory=list)
    legacy_system_flags: list[str] = Field(default_factory=list)
    financial_signals: str | None = None
    fit_score: int = Field(default=70, ge=0, le=100)
    recommended_package: str = "業務自動化パッケージ"
    recommended_case_study_id: CaseStudyId = "CS-001"
    profile_rationale: str = ""


class CreateWorkflowRequest(BaseModel):
    mode: Literal["from_listing", "from_profile_seed", "manual_discovery"] = "from_profile_seed"
    discovery: Discovery
    profile_seed: Profile | None = None


class CreateWorkflowResponse(BaseModel):
    workflow_id: str
    thread_id: str
    pipeline_status: str
    current_node: str
    pending_approval_type: str | None = None
    is_interrupted: bool


class WorkflowSummary(BaseModel):
    workflow_id: str
    company_name: str
    pipeline_status: str
    current_node: str
    lead_temperature: str | None = None
    fit_score: int | None = None
    pending_approval_type: str | None = None
    updated_at: str
    created_at: str
