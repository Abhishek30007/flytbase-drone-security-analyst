# Security policy

## Report a vulnerability

Email `abhishekkumarsaw414@gmail.com` with steps to reproduce, affected files, and impact. Do not open a public issue for unpatched security bugs.

## Threat model and controls

- **Untrusted video captions:** Camera frames and upstream vision outputs can contain indirect prompt injections. `backend/app/guard.py` strips adversarial instruction phrases and wraps frame text in escaped `<untrusted_frame_data>` tags before any LLM prompt.
- **Alert visibility:** Detected injections emit a `HIGH` severity `PROMPT_INJECTION_ATTEMPT` alert and appear in the **GUARD DIFF** tab.
- **Secrets handling:** `.env` and `.env.*` (except `.env.example`) are ignored by git. Configure `GEMINI_API_KEY` and `HF_TOKEN` only in your local shell or deployment platform environment settings.
- **Bounded agent loops:** The LangGraph analyst workflow enforces `max_steps <= 8` (default `4`) and a fixed `recursion_limit` to prevent runaway API calls.
