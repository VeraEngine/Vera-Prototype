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
  - `age_estimation`: webcam + `face-api.js` in the browser, with a demo fallback if models are unavailable
  - `hard_id_check`: manual high-assurance prototype route
- Demo relying-party page for local testing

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

Example response:

```json
{
  "verification_id": "m0Example123",
  "verification_url": "http://localhost:8000/verify/m0Example123",
  "status_url": "http://localhost:8000/api/verifications/m0Example123",
  "expires_at": "2026-03-23T15:00:00Z"
}
```

### 2. Send the user to Vera

Open the returned `verification_url`.

### 3. Vera redirects back with a code

After completion, Vera redirects the browser to:

```text
{redirect_uri}?code=one-time-code&state=original-state
```

### 4. Exchange the one-time code

```bash
curl -X POST http://localhost:8000/api/verifications/exchange \
  -H "Content-Type: application/json" \
  -d '{"code":"one-time-code"}'
```

Example response:

```json
{
  "verification_id": "m0Example123",
  "status": "verified",
  "age_group": "18_plus",
  "method": "digital_id",
  "verified_at": "2026-03-23T14:48:00Z",
  "evidence": "Prototype digital identity hand-off"
}
```

## Notes for the prototype

- This is intentionally not a production trust framework.
- There is no client authentication yet for relying parties.
- The age-estimation path runs in the browser and does not upload frames to the API.
- If `face-api.js` model files cannot be loaded from CDN, the UI falls back to a safe demo path so local testing still works.
- Because sessions live in memory, restarting the container clears all active verifications.
