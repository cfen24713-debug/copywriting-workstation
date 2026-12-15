"""Pydantic request models for JSON endpoints.

Models intentionally allow extra fields: several endpoints accept an optional
``module_id`` and older frontends may send additional context.  Known fields
are type-checked and bounded here instead of being trusted as arbitrary JSON.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ApiRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    module_id: str | None = None


class AdaptPlatformRequest(ApiRequest):
    copy_text: str = ""
    source_platform: str = "小红书"
    target_platform: str = "抖音"


class ProductSearchRequest(ApiRequest):
    keyword: str = Field(default="", max_length=200)


class IntegrateInfoRequest(ApiRequest):
    visual_info: str = ""
    dimensions: dict[str, Any] = Field(default_factory=dict)


class GenerateCopyRequest(ApiRequest):
    product_brief: dict[str, Any] = Field(default_factory=dict)
    platform: str = "小红书"
    copy_type: str = "种草文案"


class BatchGenerateRequest(ApiRequest):
    product_brief: dict[str, Any] = Field(default_factory=dict)
    platforms: list[str] = Field(
        default_factory=lambda: ["小红书", "抖音", "视频号", "快手"],
        max_length=16,
    )


class FetchUrlRequest(ApiRequest):
    url: str = Field(default="", max_length=4096)
    timeout: int = Field(default=60, ge=1, le=300)


class TranscribeUrlRequest(ApiRequest):
    url: str = Field(default="", max_length=4096)


class ImportDataServiceRequest(ApiRequest):
    file_path: str = Field(default="", max_length=4096)


class AnalyzeVideoUrlRequest(ApiRequest):
    url: str = Field(default="", max_length=4096)
    api_key: str = ""
    api_base: str = "https://api.openai.com/v1"
    model: str = "gpt-4o"
    api_protocol: str = "openai"
    max_frames: int = Field(default=8, ge=2, le=16)


class OptimizeCopyRequest(ApiRequest):
    original_copy: str = ""
    product_info: dict[str, Any] = Field(default_factory=dict)


class StoryboardRequest(ApiRequest):
    copy_text: str = ""
    product_info: dict[str, Any] = Field(default_factory=dict)
    platform: str = "抖音"
    shot_count: int = Field(default=8, ge=1, le=20)


class AnalyzeReferenceRequest(ApiRequest):
    reference_text: str = ""


class RewriteCopyRequest(ApiRequest):
    reference_text: str = ""
    reference_analysis: Any = ""
    viral_formula: str = ""
    product_brief: dict[str, Any] = Field(default_factory=dict)
    platform: str = "小红书"


class LlmConfigRequest(ApiRequest):
    api_protocol: str | None = None
    api_base: str | None = None
    api_key: str | None = None
    api_auth_header: str | None = None
    model: str | None = None
    vision_model: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    anthropic_version: str | None = None
    profile_name: str = ""


class SwitchProfileRequest(ApiRequest):
    profile_name: str = ""


class ModelHistoryRequest(ApiRequest):
    action: str = "update"
    changed_fields: dict[str, Any] = Field(default_factory=dict)
    previous: dict[str, Any] = Field(default_factory=dict)


class ModuleConfigRequest(ApiRequest):
    mode: str = "default"
    profile: str | None = None
    custom: dict[str, Any] | None = None


class PromptSlotRequest(ApiRequest):
    slot: str = ""
    system_prompt: str = ""


class PromptSkillRequest(ApiRequest):
    name: str = ""
    content: str = ""
