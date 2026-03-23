from __future__ import annotations

import base64
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import mediapipe as mp
import numpy as np

from api.models import LivenessPrompt

PROMPT_SEQUENCE = [
    LivenessPrompt.CENTER,
    LivenessPrompt.TURN_LEFT,
    LivenessPrompt.TURN_RIGHT,
    LivenessPrompt.MOVE_CLOSER,
]

MIN_SHARPNESS = float(os.getenv("VERA_MIN_SHARPNESS", "45"))
MIN_FACE_AREA_RATIO = float(os.getenv("VERA_MIN_FACE_AREA_RATIO", "0.05"))
TURN_YAW_THRESHOLD = float(os.getenv("VERA_TURN_YAW_THRESHOLD", "0.035"))
CLOSER_SCALE_RATIO = float(os.getenv("VERA_CLOSER_SCALE_RATIO", "1.18"))
AGE_MODEL_PATH = Path(os.getenv("VERA_AGE_MODEL_PATH", "models/age/ssrnet.onnx"))

_FACE_MESH = mp.solutions.face_mesh.FaceMesh(
    static_image_mode=True,
    max_num_faces=1,
    refine_landmarks=False,
    min_detection_confidence=0.5,
)


@dataclass
class FrameSignal:
    prompt: LivenessPrompt
    sharpness: float
    area_ratio: float
    yaw_balance: float


@dataclass
class LivenessAnalysis:
    passed: bool
    evidence: str
    detail: str
    prompts_checked: list[LivenessPrompt]


def age_estimation_available() -> bool:
    return AGE_MODEL_PATH.exists()


def analyze_frame_bundle(frames: Iterable[tuple[LivenessPrompt, str]]) -> LivenessAnalysis:
    signals: list[FrameSignal] = []

    for prompt, image_data in frames:
        image = decode_image(image_data)
        signal = extract_signal(image, prompt)
        signals.append(signal)

    if [signal.prompt for signal in signals] != PROMPT_SEQUENCE:
        return LivenessAnalysis(
            passed=False,
            evidence="challenge_mismatch",
            detail="Captured prompts did not match the expected liveness sequence.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    center, left, right, closer = signals

    if center.area_ratio < MIN_FACE_AREA_RATIO:
        return LivenessAnalysis(
            passed=False,
            evidence="face_too_small",
            detail="Move closer to the camera so the face fills more of the frame.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    if min(signal.sharpness for signal in signals) < MIN_SHARPNESS:
        return LivenessAnalysis(
            passed=False,
            evidence="low_texture_confidence",
            detail="Image detail was too soft to trust the liveness challenge. Improve lighting and focus.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    if left.yaw_balance > -TURN_YAW_THRESHOLD:
        return LivenessAnalysis(
            passed=False,
            evidence="left_turn_missing",
            detail="The left-turn challenge was not detected clearly enough.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    if right.yaw_balance < TURN_YAW_THRESHOLD:
        return LivenessAnalysis(
            passed=False,
            evidence="right_turn_missing",
            detail="The right-turn challenge was not detected clearly enough.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    if closer.area_ratio < center.area_ratio * CLOSER_SCALE_RATIO:
        return LivenessAnalysis(
            passed=False,
            evidence="closer_step_missing",
            detail="The move-closer challenge was not detected clearly enough.",
            prompts_checked=[signal.prompt for signal in signals],
        )

    return LivenessAnalysis(
        passed=True,
        evidence=(
            f"challenge_passed sharpness={min(signal.sharpness for signal in signals):.1f} "
            f"yaw=({left.yaw_balance:.3f},{right.yaw_balance:.3f}) "
            f"scale={closer.area_ratio / max(center.area_ratio, 1e-6):.2f}"
        ),
        detail="Challenge-response liveness checks passed. A server-side age model can now process the frames.",
        prompts_checked=[signal.prompt for signal in signals],
    )


def decode_image(image_data: str) -> np.ndarray:
    encoded = image_data.split(",", 1)[1] if image_data.startswith("data:") else image_data
    buffer = base64.b64decode(encoded)
    image = cv2.imdecode(np.frombuffer(buffer, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Captured frame could not be decoded.")
    return image


def extract_signal(image: np.ndarray, prompt: LivenessPrompt) -> FrameSignal:
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    result = _FACE_MESH.process(rgb)

    if not result.multi_face_landmarks or len(result.multi_face_landmarks) != 1:
        raise ValueError("Exactly one face must be visible in every captured frame.")

    landmarks = result.multi_face_landmarks[0].landmark
    height, width = image.shape[:2]
    points = np.array([(landmark.x * width, landmark.y * height) for landmark in landmarks], dtype=np.float32)

    min_xy = points.min(axis=0)
    max_xy = points.max(axis=0)
    face_width = max(max_xy[0] - min_xy[0], 1.0)
    face_height = max(max_xy[1] - min_xy[1], 1.0)
    area_ratio = float((face_width * face_height) / float(width * height))

    left_eye = average_points(points, [33, 133, 159, 145])
    right_eye = average_points(points, [362, 263, 386, 374])
    nose_tip = points[1]
    interocular = max(np.linalg.norm(right_eye - left_eye), 1.0)
    left_distance = np.linalg.norm(nose_tip - left_eye)
    right_distance = np.linalg.norm(nose_tip - right_eye)
    yaw_balance = float((left_distance - right_distance) / interocular)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    return FrameSignal(
        prompt=prompt,
        sharpness=sharpness,
        area_ratio=area_ratio,
        yaw_balance=yaw_balance,
    )


def average_points(points: np.ndarray, indices: list[int]) -> np.ndarray:
    return np.mean(points[indices], axis=0)
