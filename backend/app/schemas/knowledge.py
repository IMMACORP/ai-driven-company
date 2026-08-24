"""Pydantic schemas — Knowledge Base API (case studies + prompts)."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

_CS_ID = re.compile(r"^CS-\d{3}$")


class CaseStudyBase(BaseModel):
    title_ja: str = Field(min_length=1)
    title_vi: str | None = None
    hook_message: str = Field(min_length=1)
    pain_signals: list[str] = Field(default_factory=list)
    solution_summary: str = Field(min_length=1)
    roi_metrics: dict[str, Any] = Field(default_factory=dict)
    poc_hook: str = Field(min_length=1)
    keigo_hook: str = Field(min_length=1)
    is_active: bool = True


class CaseStudyCreate(CaseStudyBase):
    id: str = Field(min_length=6, max_length=6)

    @field_validator("id")
    @classmethod
    def validate_id(cls, v: str) -> str:
        v = v.strip().upper()
        if not _CS_ID.match(v):
            raise ValueError("id phải có dạng CS-XXX (ví dụ CS-005)")
        return v


class CaseStudyUpdate(CaseStudyBase):
    pass


class CaseStudyResponse(CaseStudyBase):
    id: str
    created_at: str | None = None
    updated_at: str | None = None


# ── Scan Criteria (bộ tiêu chí quét lead — [12-criteria-scan]) ──

_KEY_RE = re.compile(r"^[a-z0-9_]{3,40}$")


class SizeCriteria(BaseModel):
    employee_min: int | None = None
    employee_max: int | None = None
    weight: float = 1.0


class FoundedCriteria(BaseModel):
    year_min: int | None = None
    year_max: int | None = None
    prefer_legacy: bool = True
    weight: float = 0.8


class LocationCriteria(BaseModel):
    prefectures: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    weight: float = 1.0


class DomainCriteria(BaseModel):
    industries: list[str] = Field(default_factory=list)
    exclude_industries: list[str] = Field(default_factory=list)
    exclude_name_keywords: list[str] = Field(default_factory=list)
    weight: float = 1.0


class PainpointCriteria(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    predict: bool = True
    weight: float = 1.2


class ScanCriteriaConfig(BaseModel):
    discovery_source: str = "all"
    company_size: SizeCriteria = Field(default_factory=SizeCriteria)
    founded: FoundedCriteria = Field(default_factory=FoundedCriteria)
    location: LocationCriteria = Field(default_factory=LocationCriteria)
    domain: DomainCriteria = Field(default_factory=DomainCriteria)
    painpoints: PainpointCriteria = Field(default_factory=PainpointCriteria)

    @field_validator("discovery_source")
    @classmethod
    def validate_source(cls, v: str) -> str:
        # "both" là tên cũ (giữ tương thích config đã lưu) → chuẩn hoá thành "all".
        if v == "both":
            return "all"
        if v not in ("gbizinfo", "houjin", "web", "all"):
            raise ValueError("discovery_source phải là gbizinfo | houjin | web | all")
        return v


class ScanCriteriaCreate(BaseModel):
    criteria_key: str
    name: str = Field(min_length=1)
    description: str | None = None
    config: ScanCriteriaConfig = Field(default_factory=ScanCriteriaConfig)

    @field_validator("criteria_key")
    @classmethod
    def validate_key(cls, v: str) -> str:
        v = v.strip().lower()
        if not _KEY_RE.match(v):
            raise ValueError("criteria_key: 3–40 ký tự [a-z0-9_]")
        return v


class ScanCriteriaUpdate(BaseModel):
    config: ScanCriteriaConfig
    version: str | None = None  # bỏ qua — version tự tăng 1 ở server
    name: str | None = None
    description: str | None = None
