from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class VerificationMethod(str, Enum):
    DIGITAL_ID = "digital_id"
    AGE_ESTIMATION = "age_estimation"
    HARD_ID_CHECK = "hard_id_check"


class VerificationStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    EXCHANGED = "exchanged"
    EXPIRED = "expired"


class AgeGroup(str, Enum):
    UNDER_13 = "under_13"
    BETWEEN_13_15 = "13_15"
    BETWEEN_16_17 = "16_17"
    ADULT = "18_plus"


class LivenessPrompt(str, Enum):
    CENTER = "center_face"
    TURN_LEFT = "turn_face_left"
    TURN_RIGHT = "turn_face_right"
    MOVE_CLOSER = "move_closer"


class CreateVerificationRequest(BaseModel):
    redirect_uri: HttpUrl
    state: str | None = Field(default=None, max_length=256)
    client_name: str = Field(default="Generic Web App", max_length=120)
    policy: str = Field(
        default="adult_content",
        description="Prototype policy name requested by the relying party.",
        max_length=120,
    )


class CreateVerificationResponse(BaseModel):
    verification_id: str
    verification_url: str
    status_url: str
    expires_at: datetime


class VerificationSessionView(BaseModel):
    verification_id: str
    client_name: str
    policy: str
    redirect_uri: HttpUrl
    state: str | None
    status: VerificationStatus
    selected_method: VerificationMethod | None = None
    age_group: AgeGroup | None = None
    created_at: datetime
    expires_at: datetime
    completed_at: datetime | None = None
    age_estimation_prompts: list[LivenessPrompt] = Field(default_factory=list)
    age_estimation_available: bool = False


class SessionStatusResponse(BaseModel):
    verification_id: str
    status: VerificationStatus
    selected_method: VerificationMethod | None = None
    age_group: AgeGroup | None = None
    expires_at: datetime
    callback_code_issued: bool


class CompleteVerificationRequest(BaseModel):
    method: VerificationMethod
    age_group: AgeGroup
    evidence: str | None = Field(
        default=None,
        max_length=240,
        description="Non-sensitive prototype note about how the decision was reached.",
    )


class CompleteVerificationResponse(BaseModel):
    verification_id: str
    status: Literal["completed"]
    redirect_to: str


class ExchangeCodeRequest(BaseModel):
    code: str = Field(min_length=8, max_length=128)


class ExchangeCodeResponse(BaseModel):
    verification_id: str
    status: Literal["verified"]
    age_group: AgeGroup
    method: VerificationMethod
    verified_at: datetime
    evidence: str | None = None


class CapturedFrame(BaseModel):
    prompt: LivenessPrompt
    image_data: str = Field(
        description="A base64 data URL or raw base64 JPEG/PNG image captured in the browser.",
        min_length=64,
    )


class AgeEstimationAnalysisRequest(BaseModel):
    frames: list[CapturedFrame] = Field(min_length=4, max_length=8)


class AgeEstimationAnalysisResponse(BaseModel):
    verification_id: str
    liveness_passed: bool
    analysis_status: Literal["passed", "failed", "unavailable"]
    evidence: str
    prompts_checked: list[LivenessPrompt]
    age_estimation_available: bool
    detail: str


class VerificationRecord(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    verification_id: str
    client_name: str
    policy: str
    redirect_uri: str
    state: str | None
    status: VerificationStatus
    created_at: datetime
    expires_at: datetime
    completed_at: datetime | None = None
    selected_method: VerificationMethod | None = None
    age_group: AgeGroup | None = None
    evidence: str | None = None
    callback_code: str | None = None
    callback_code_issued_at: datetime | None = None
    callback_code_exchanged_at: datetime | None = None
