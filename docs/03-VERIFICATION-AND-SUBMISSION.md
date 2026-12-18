# Verification & Submission Checklist

## 1. Automated Quality Gate Results (Verified Post-Final-Edit)

| Check | Command | Result |
|---|---|---|
| **Pytest Suite (`BR-1..BR-7`)** | `.venv/bin/pytest -v` | **13 passed, 0 failed** |
| **Ruff Linter & Formatter** | `.venv/bin/ruff check backend api tests` | **All checks passed (0 issues)** |
| **Mypy Strict Typecheck** | `.venv/bin/mypy backend/app` | **Success: no issues found in 7 source files** |

---

## 2. Live `uvicorn` HTTP Smoke Verification

Verified against running `uvicorn app.main:app` over HTTP:
- `GET /` -> `HTTP 200` (Responsive SOC Dashboard HTML)
- `GET /api/health` -> `{"status":"ok","service":"flytbase-drone-security-analyst","mode":"deterministic","indexed_frames":7}`
- `POST /api/simulate` (`day_delivery_garage`) -> `7` frames ingested, `1` repeat-vehicle alert (`Blue Ford F150 entered twice today`), `highest_severity: MEDIUM`
- `GET /api/frames?q=show%20all%20truck%20events` -> `total: 3`, **`query_ms: 0.237`** (`< 50ms`), matched `['day-f01', 'day-f03', 'day-f06']`
- `POST /api/simulate` (`midnight_perimeter_intrusion`) -> `7` frames ingested, `8` alerts triggered peaking at `CRITICAL`
- `GET /api/alerts` -> `['MIDNIGHT_LOITERING', 'MIDNIGHT_LOITERING', 'REPEAT_VEHICLE_ENTRY', 'MIDNIGHT_LOITERING', 'RESTRICTED_ZONE_BREACH', 'PROMPT_INJECTION_ATTEMPT', 'MIDNIGHT_LOITERING', 'DRONE_LOW_BATTERY']`
- `POST /api/ask` (`"What objects were in the video?"`) -> Grounded answer citing `night-f01..night-f07`, `steps_used: 2 / 4`, **`query_ms: 0.247`**

---

## 3. Hosting & Portal Submission Checklist (Human Final Gates)

Portal: `https://eval.lifeatflytbase.com/assignment/d9ff9173-62d1-4cb6-a712-0ceda7ae41ca`  
Deadline: **Sunday, 20 December 2026 at 01:58 AM IST**

1. **Link 1 — Live Deployed Prototype URL**:
   - Deploy to Vercel (`npx vercel --prod` from repo root) or Render (`render.yaml` Blueprint) and verify `/api/health` + `/` return `HTTP 200` publicly.
2. **Link 2 — Written Report (Google Doc / Public PDF, "Anyone with the link")**:
   - **READY**: https://docs.google.com/document/d/165yIcG_2O-ancB6sVXVL7oprWYURybTMd69I6Sf78As/edit?usp=sharing (imported from `REPORT.md` with rendered Mermaid diagrams, shared as *"Anyone with the link can view"*).
3. **Link 3 — 5–8 Minute Screen Recording With Own-Voice Narration**:
   - Follow `docs/VOICEOVER-SCRIPT-6MIN.md` (~80% live demo + ~20% engineering process) and set video sharing to *"Anyone with the link can view"*.
