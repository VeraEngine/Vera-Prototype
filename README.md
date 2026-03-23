# Vera Prototype

Vera Prototype is a lightweight age-verification service built to behave like a tiny OAuth-style broker:

1. A relying site creates a verification session.
2. Vera returns a hosted verification URL.
3. The user completes one of three checks.
4. Vera redirects back with a one-time `code`.
5. The relying site exchanges that `code` for an age group only.

The prototype keeps all verification state in memory, expires sessions automatically, and stores nothing long term.

## What is implemented

- Python `FastAPI` API
- Static browser UI served by the same container
- In-memory session storage with TTL cleanup
- One-time callback code exchange
- Three verification routes:
  - `digital_id`: simulated success path for EU Wallet / GOV.UK style integrations
  - `age_estimation`: browser capture with backend challenge-response liveness analysis in Python
  - `hard_id_check`: manual high-assurance prototype route
- Demo relying-party page for local testing
- Fully self-hostable liveness pipeline using `mediapipe` + `opencv-python-headless`

## Local run with Docker

```bash
docker compose up --build
```

Open:

- Demo relying party: `http://localhost:8000/`
- FastAPI docs: `http://localhost:8000/docs`

## Environment

Copy values from `.env.example` if you want to change them:

- `VERA_APP_URL`: public base URL used to construct verification links
- `VERA_SESSION_TTL_MINUTES`: in-memory session lifetime
- `VERA_CLEANUP_INTERVAL_SECONDS`: cleanup loop interval
- `VERA_AGE_MODEL_PATH`: expected local path for a server-side age model
- `VERA_MIN_SHARPNESS`: minimum texture/focus score accepted during liveness challenge
- `VERA_TURN_YAW_THRESHOLD`: minimum head-turn signal expected for left/right prompts
- `VERA_CLOSER_SCALE_RATIO`: minimum face-size increase expected for the move-closer prompt

## Age-estimation route

The age-estimation route now works in two layers:

1. The browser captures prompted frames from the webcam.
2. The Python backend runs open-source liveness checks against those frames.

The current prototype includes the backend liveness challenge and a pluggable server-side age-model path, but it does not bundle third-party age-model weights in the repository yet.

### Challenge prompts

The browser captures these prompts in order:

1. `center_face`
2. `turn_face_left`
3. `turn_face_right`
4. `move_closer`

The backend validates:

- exactly one face in every frame
- image sharpness above a threshold
- left and right turn deltas from facial landmarks
- closer-step scale increase

This is stronger than trusting browser-side age output alone, but it is still a prototype liveness check rather than a production-grade anti-spoof stack.

## API flow

### 1. Create a verification session

```bash
curl -X POST http://localhost:8000/api/verifications \
  -H "Content-Type: application/json" \
  -d '{
    "client_name": "Generic Web App",
    "policy": "adult_content",
    "redirect_uri": "http://localhost:8000/demo/callback",
    "state": "demo-state-123"
  }'
```

### 2. Send the user to Vera

Open the returned `verification_url`.

### 3. Age-estimation analysis

```bash
curl -X POST http://localhost:8000/api/verifications/{verification_id}/age-estimation/analyze \
  -H "Content-Type: application/json" \
  -d '{"frames":[...]}'
```

The response tells you whether liveness passed and whether a local age model is available.

### 4. Vera redirects back with a code

After verification completes, Vera redirects the browser to:

```text
{redirect_uri}?code=one-time-code&state=original-state
```

### 5. Exchange the one-time code

```bash
curl -X POST http://localhost:8000/api/verifications/exchange \
  -H "Content-Type: application/json" \
  -d '{"code":"one-time-code"}'
```

## Notes for the prototype

- This is intentionally not a production trust framework.
- There is no client authentication yet for relying parties.
- The age-estimation route no longer trusts browser-side age decisions.
- The backend liveness checks are open source and self-hostable.
- A bundled server-side age model is still the next integration step.
- Because sessions live in memory, restarting the container clears all active verifications.
