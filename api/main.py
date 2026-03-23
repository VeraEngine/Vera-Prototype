from __future__ import annotations

import asyncio
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.age_estimation import PROMPT_SEQUENCE, age_estimation_available, analyze_frame_bundle
from api.models import (
    AgeEstimationAnalysisRequest,
    AgeEstimationAnalysisResponse,
    CompleteVerificationRequest,
    CompleteVerificationResponse,
    CreateVerificationRequest,
    CreateVerificationResponse,
    ExchangeCodeRequest,
    ExchangeCodeResponse,
    SessionStatusResponse,
    VerificationMethod,
    VerificationRecord,
    VerificationSessionView,
    VerificationStatus,
)

SESSION_TTL_MINUTES = int(os.getenv("VERA_SESSION_TTL_MINUTES", "15"))
CLEANUP_INTERVAL_SECONDS = int(os.getenv("VERA_CLEANUP_INTERVAL_SECONDS", "30"))
APP_URL = os.getenv("VERA_APP_URL", "http://localhost:8000")

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"

app = FastAPI(
    title="Vera Prototype",
    version="0.2.0",
    description="A lightweight age-verification prototype with OAuth-style callbacks.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_sessions: dict[str, VerificationRecord] = {}
_lock = asyncio.Lock()
_cleanup_task: asyncio.Task[None] | None = None


@app.on_event("startup")
async def startup() -> None:
    global _cleanup_task
    _cleanup_task = asyncio.create_task(_cleanup_expired_sessions())


@app.on_event("shutdown")
async def shutdown() -> None:
    global _cleanup_task
    if _cleanup_task:
        _cleanup_task.cancel()
        try:
            await _cleanup_task
        except asyncio.CancelledError:
            pass


app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
async def root() -> FileResponse:
    return FileResponse(WEB_DIR / "demo.html")


@app.get("/demo")
async def demo_page() -> FileResponse:
    return FileResponse(WEB_DIR / "demo.html")


@app.get("/demo/callback")
async def demo_callback_page() -> FileResponse:
    return FileResponse(WEB_DIR / "demo.html")


@app.post("/api/verifications", response_model=CreateVerificationResponse)
async def create_verification(payload: CreateVerificationRequest) -> CreateVerificationResponse:
    now = utc_now()
    verification_id = secrets.token_urlsafe(12)
    expires_at = now + timedelta(minutes=SESSION_TTL_MINUTES)

    record = VerificationRecord(
        verification_id=verification_id,
        client_name=payload.client_name,
        policy=payload.policy,
        redirect_uri=str(payload.redirect_uri),
        state=payload.state,
        status=VerificationStatus.PENDING,
        created_at=now,
        expires_at=expires_at,
    )

    async with _lock:
        _sessions[verification_id] = record

    return CreateVerificationResponse(
        verification_id=verification_id,
        verification_url=f"{APP_URL}/verify/{verification_id}",
        status_url=f"{APP_URL}/api/verifications/{verification_id}",
        expires_at=expires_at,
    )


@app.get("/api/verifications/{verification_id}", response_model=SessionStatusResponse)
async def get_verification_status(verification_id: str) -> SessionStatusResponse:
    record = await get_session_or_404(verification_id)
    return SessionStatusResponse(
        verification_id=record.verification_id,
        status=record.status,
        selected_method=record.selected_method,
        age_group=record.age_group,
        expires_at=record.expires_at,
        callback_code_issued=record.callback_code is not None,
    )


@app.get("/api/verifications/{verification_id}/session", response_model=VerificationSessionView)
async def get_verification_session(verification_id: str) -> VerificationSessionView:
    record = await get_session_or_404(verification_id)
    return VerificationSessionView(
        verification_id=record.verification_id,
        client_name=record.client_name,
        policy=record.policy,
        redirect_uri=record.redirect_uri,
        state=record.state,
        status=record.status,
        selected_method=record.selected_method,
        age_group=record.age_group,
        created_at=record.created_at,
        expires_at=record.expires_at,
        completed_at=record.completed_at,
        age_estimation_prompts=PROMPT_SEQUENCE,
        age_estimation_available=age_estimation_available(),
    )


@app.post(
    "/api/verifications/{verification_id}/complete",
    response_model=CompleteVerificationResponse,
)
async def complete_verification(
    verification_id: str,
    payload: CompleteVerificationRequest,
) -> CompleteVerificationResponse:
    return await finalize_verification(
        verification_id,
        method=payload.method,
        age_group=payload.age_group,
        evidence=payload.evidence,
    )


@app.post(
    "/api/verifications/{verification_id}/age-estimation/analyze",
    response_model=AgeEstimationAnalysisResponse,
)
async def analyze_age_estimation(
    verification_id: str,
    payload: AgeEstimationAnalysisRequest,
) -> AgeEstimationAnalysisResponse:
    record = await get_session_or_404(verification_id)
    ensure_session_active(record)

    try:
        analysis = analyze_frame_bundle((frame.prompt, frame.image_data) for frame in payload.frames)
    except ValueError as exc:
        return AgeEstimationAnalysisResponse(
            verification_id=verification_id,
            liveness_passed=False,
            analysis_status="failed",
            evidence="capture_invalid",
            prompts_checked=[frame.prompt for frame in payload.frames],
            age_estimation_available=age_estimation_available(),
            detail=str(exc),
        )

    if not analysis.passed:
        return AgeEstimationAnalysisResponse(
            verification_id=verification_id,
            liveness_passed=False,
            analysis_status="failed",
            evidence=analysis.evidence,
            prompts_checked=analysis.prompts_checked,
            age_estimation_available=age_estimation_available(),
            detail=analysis.detail,
        )

    if not age_estimation_available():
        return AgeEstimationAnalysisResponse(
            verification_id=verification_id,
            liveness_passed=True,
            analysis_status="unavailable",
            evidence=analysis.evidence,
            prompts_checked=analysis.prompts_checked,
            age_estimation_available=False,
            detail=(
                "Open-source liveness checks passed, but no local server-side age model is mounted yet. "
                "Add a model file at VERA_AGE_MODEL_PATH to complete age estimation fully on the backend."
            ),
        )

    return AgeEstimationAnalysisResponse(
        verification_id=verification_id,
        liveness_passed=True,
        analysis_status="unavailable",
        evidence=analysis.evidence,
        prompts_checked=analysis.prompts_checked,
        age_estimation_available=True,
        detail="A local age model path exists, but age inference is not wired in this prototype yet.",
    )


@app.post("/api/verifications/exchange", response_model=ExchangeCodeResponse)
async def exchange_code(payload: ExchangeCodeRequest) -> ExchangeCodeResponse:
    async with _lock:
        record = next(
            (session for session in _sessions.values() if session.callback_code == payload.code),
            None,
        )
        if not record:
            raise HTTPException(status_code=404, detail="Verification code not found.")

        ensure_session_active(record, allow_completed=True)

        if record.callback_code_exchanged_at is not None:
            raise HTTPException(status_code=409, detail="Verification code has already been used.")

        if not record.age_group or not record.selected_method or not record.completed_at:
            raise HTTPException(status_code=409, detail="Verification is not ready for exchange.")

        record.callback_code_exchanged_at = utc_now()
        record.status = VerificationStatus.EXCHANGED

        return ExchangeCodeResponse(
            verification_id=record.verification_id,
            status="verified",
            age_group=record.age_group,
            method=record.selected_method,
            verified_at=record.completed_at,
            evidence=record.evidence,
        )


@app.get("/verify/{verification_id}")
async def verify_page(verification_id: str) -> FileResponse:
    await get_session_or_404(verification_id)
    return FileResponse(WEB_DIR / "index.html")


async def finalize_verification(
    verification_id: str,
    *,
    method: VerificationMethod,
    age_group,
    evidence: str | None,
) -> CompleteVerificationResponse:
    async with _lock:
        record = await get_session_or_404(verification_id, acquire_lock=False)
        ensure_session_active(record)

        if record.status == VerificationStatus.COMPLETED:
            redirect_to = build_redirect_url(record.redirect_uri, record.callback_code, record.state)
            return CompleteVerificationResponse(
                verification_id=record.verification_id,
                status="completed",
                redirect_to=redirect_to,
            )

        record.status = VerificationStatus.COMPLETED
        record.selected_method = method
        record.age_group = age_group
        record.evidence = evidence
        record.completed_at = utc_now()
        record.callback_code = secrets.token_urlsafe(24)
        record.callback_code_issued_at = record.completed_at

    redirect_to = build_redirect_url(record.redirect_uri, record.callback_code, record.state)
    return CompleteVerificationResponse(
        verification_id=record.verification_id,
        status="completed",
        redirect_to=redirect_to,
    )


async def get_session_or_404(
    verification_id: str,
    *,
    acquire_lock: bool = True,
) -> VerificationRecord:
    if acquire_lock:
        async with _lock:
            return _get_session_or_404_unlocked(verification_id)
    return _get_session_or_404_unlocked(verification_id)


def _get_session_or_404_unlocked(verification_id: str) -> VerificationRecord:
    record = _sessions.get(verification_id)
    if not record:
        raise HTTPException(status_code=404, detail="Verification session not found.")
    if record.expires_at <= utc_now() and record.status != VerificationStatus.EXPIRED:
        record.status = VerificationStatus.EXPIRED
    if record.status == VerificationStatus.EXPIRED:
        raise HTTPException(status_code=410, detail="Verification session has expired.")
    return record


def ensure_session_active(record: VerificationRecord, *, allow_completed: bool = False) -> None:
    if record.expires_at <= utc_now():
        record.status = VerificationStatus.EXPIRED
        raise HTTPException(status_code=410, detail="Verification session has expired.")

    if record.status == VerificationStatus.EXCHANGED:
        raise HTTPException(status_code=409, detail="Verification has already been exchanged.")

    if not allow_completed and record.status == VerificationStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="Verification is already completed.")


def build_redirect_url(redirect_uri: str, code: str | None, state: str | None) -> str:
    parsed = urlsplit(redirect_uri)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params["code"] = code or ""
    if state:
        params["state"] = state
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(params), parsed.fragment))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def _cleanup_expired_sessions() -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        now = utc_now()
        async with _lock:
            expired_ids = [
                session_id
                for session_id, session in _sessions.items()
                if session.expires_at <= now
            ]
            for session_id in expired_ids:
                _sessions.pop(session_id, None)
