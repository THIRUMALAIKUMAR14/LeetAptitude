"""Schemas and shared constants for the Hybrid AI Tutor."""

from __future__ import annotations

from pydantic import BaseModel, Field

AI_MODES: dict[str, str] = {
    "explain": "Explain this question clearly step-by-step.",
    "simple_english": "Explain in very simple, everyday English suitable for a student who struggles with math.",
    "tamil": "Explain naturally in clear Tamil script while keeping mathematical numbers and symbols readable.",
    "tanglish": "Explain in friendly conversational Tanglish (Tamil written in English letters) like a helpful Tamil aptitude trainer teaching a college student.",
    "hint": "Give only a helpful 2-line hint to guide the student without revealing the final calculation or final answer.",
    "shortcut": "Show a fast shortcut or mental math trick ONLY if mathematically valid for this problem.",
    "formula": "Explain the exact mathematical formula(s) used, what each variable means, and why the formula applies here.",
    "mistake": "Explain specifically why the student's selected wrong answer is incorrect and how to avoid that mistake.",
    "similar_example": "Create one clearly labeled NEW practice example with different numbers and show its full step-by-step solution.",
    "beginner": "Explain like I am a complete beginner learning this concept for the very first time, defining every term.",
    "alternative": "Show a valid alternative solving method (such as ratio, algebra, back-substitution, or option elimination).",
}

SUPPORTED_LANGUAGES: dict[str, str] = {
    "english": "English",
    "tamil": "Tamil",
    "tanglish": "Tanglish",
}

MODE_DEFAULT_LANGUAGE: dict[str, str] = {
    "tamil": "tamil",
    "tanglish": "tanglish",
}

# Validation categories specified by architecture
VALIDATION_DETERMINISTICALLY_VERIFIED = "DETERMINISTICALLY_VERIFIED"
VALIDATION_ANSWER_MATCH_ONLY = "ANSWER_MATCH_ONLY"
VALIDATION_NEEDS_REVIEW = "NEEDS_REVIEW"
VALIDATION_CONFLICTING_ANSWER = "CONFLICTING_ANSWER"
VALIDATION_ADMIN_APPROVED = "ADMIN_APPROVED"
VALIDATION_REJECTED = "REJECTED"

TRUSTED_VALIDATION_STATUSES = {
    VALIDATION_DETERMINISTICALLY_VERIFIED,
    VALIDATION_ANSWER_MATCH_ONLY,
    VALIDATION_ADMIN_APPROVED,
}

# Private/context-dependent modes must never leak student data into shared cache
STUDENT_SPECIFIC_MODES = {"mistake"}


class AptiAIExplainRequest(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    mode: str = Field(default="explain", max_length=32)
    language: str = Field(default="", max_length=16)
    selected_answer: str = Field(default="", max_length=2)
    source: str = Field(default="learn", max_length=32)
    force_refresh: bool = False


class AptiAIFeedbackRequest(BaseModel):
    explanation_id: int | None = None
    question_id: str = Field(min_length=1, max_length=64)
    mode: str = Field(default="explain", max_length=32)
    language: str = Field(default="english", max_length=16)
    helpful: bool
    comment: str = Field(default="", max_length=500)


class AptiAIReportRequest(BaseModel):
    explanation_id: int | None = None
    question_id: str = Field(min_length=1, max_length=64)
    mode: str = Field(default="explain", max_length=32)
    language: str = Field(default="english", max_length=16)
    reason: str = Field(default="Incorrect mathematical explanation", min_length=3, max_length=1000)


class AdminAISettingsUpdate(BaseModel):
    ai_enabled: bool | None = None
    provider_mode: str | None = Field(default=None, pattern="^(hybrid|gemini|ollama|local_only)$")
    gemini_enabled: bool | None = None
    gemini_model: str | None = Field(default=None, max_length=80)
    gemini_daily_request_budget: int | None = Field(default=None, ge=0, le=10000)
    ollama_enabled: bool | None = None
    ollama_model: str | None = Field(default=None, max_length=80)
    ollama_max_concurrent_requests: int | None = Field(default=None, ge=1, le=4)
    background_provider: str | None = Field(default=None, pattern="^(ollama|gemini)$")
    batch_size: int | None = Field(default=None, ge=1, le=50)
    user_hourly_limit: int | None = Field(default=None, ge=1, le=500)
    user_daily_limit: int | None = Field(default=None, ge=1, le=2000)
    cache_enabled: bool | None = None
    math_verification: bool | None = None


class AdminProviderTestRequest(BaseModel):
    provider: str = Field(pattern="^(gemini|ollama)$")


class AdminExplanationEditRequest(BaseModel):
    explanation_content: str = Field(min_length=10, max_length=16000)
    final_answer: str = Field(default="", max_length=16)
    note: str = Field(default="Edited by administrator", max_length=500)
    approve: bool = False


class AdminReviewActionRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class AdminGenerationStartRequest(BaseModel):
    question_ids: list[str] | None = None
    topic_id: int | None = Field(default=None, ge=0, le=38)
    modes: list[str] = Field(default_factory=lambda: ["explain"])
    languages: list[str] = Field(default_factory=lambda: ["english"])
    provider: str = Field(default="ollama", pattern="^(ollama|gemini)$")
    missing_only: bool = True
    regenerate_rejected: bool = False
    priority: int = Field(default=5, ge=1, le=10)
    limit: int = Field(default=25, ge=1, le=500)
