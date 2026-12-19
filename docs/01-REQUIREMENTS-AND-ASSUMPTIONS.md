# FlytBase Agentic AI Assignment — Requirements & Assumptions

- **Role**: Agentic AI Engineer (FlytBase)
- **Hard Deadline**: **Sunday, 20 December 2026 at 01:58 AM IST** *(in ~26 hours)*
- **Submission Portal**: `https://eval.lifeatflytbase.com/assignment/d9ff9173-62d1-4cb6-a712-0ceda7ae41ca`
- **Questions**: `hello@flytbase.com`

---

## 1. Required Deliverables (All 3 Public Links)

1. **Deployed Live Prototype URL** (interactive hosted app, not just a GitHub repo link).
2. **Written Report (PDF or Google Doc, "Anyone with the link")**: Approach & architecture flowcharts, assumptions, tool choices (`VLM/CLIP vs LLM`, agent loop design), testing & emergency scenarios, results/recommendations, explicit AI tool usage & prompts, next steps.
3. **5–8 Minute Screen Recording With Own-Voice Narration**: ~80% demo (frame analysis, alerts, frame-by-frame search, cross-frame memory summary, Q&A) + ~20% process (how problem was broken down and prompts revised). *Zero-voiceover videos are outright rejected.*

---

## 2. Numbered Business Rules (`BR-*`)

- **BR-1 (Telemetry + Frame Ingestion)**: System ingests paired simulated drone telemetry (`timestamp`, `zone`/`location`, `lat`/`lon`, `altitude_m`, `battery_pct`) and frame descriptions/captions (`"Frame 1: blue truck at gate"`), enforcing strict JSON schema validation (`Pydantic`).
- **BR-2 (Entity & Activity Normalization)**: Analyzes arriving frames to normalize detected objects (`person`, `vehicle`, color/make/model such as `blue Ford F150`) and contextualize repeats across the day (`"a blue Ford F150 entered twice today"`).
- **BR-3 (Security & Safety Alert Rules)**: Evaluates deterministic safety rules + contextual reasoning (e.g., midnight loitering `00:00–05:00` near gates/perimeters, repeated unknown vehicle entries, restricted zone entry, low battery/altitude anomaly) and logs `"Person loitering at main gate, 00:01."` with severity & actionable recommendation.
- **BR-4 (Frame-by-Frame Index & Query)**: Indexes every frame in SQLite (`FTS5` / indexed columns for `timestamp`, `zone`, `entities`, `alert_level`) so queries by time window or object (`"show all truck events"`) return exact matching frames in `<50ms`.
- **BR-5 (Agent Loop Safety & Prompt Isolation)**: Delimits untrusted frame/telemetry captions before LLM/agent summarization, enforces `max_steps` bounds (no infinite loops), and provides deterministic fallback scoring/summaries if an external LLM key is absent or rate-limited.
- **BR-6 (Standing-Out Brownie Points)**: Clean web dashboard (live telemetry playback simulator, event logs, severity alerts, searchable frame index), 1-sentence whole-video executive summary, and follow-up Q&A (`"What objects were in the video?"`) retaining full video context.
- **BR-7 (Testing & Process)**: Unit + integration tests verifying `"truck logged correctly"`, `"repeat entry count"`, `"alert raised at midnight"`, and time/object index queries (`BR-1..BR-6` traceability).

---

## 3. Explicit Assumptions & Design Choices

- **Dataset Choice**: Built-in curated multi-scenario simulated drone patrol datasets (Day Patrol, Midnight Perimeter Intrusion, High-Traffic Delivery Garage) + custom scenario uploader so reviewers can test live without uploading heavy MP4s, alongside optional OpenCV/Gemini multimodal frame-captioning adapter when an API key is provided.
- **Hybrid Inference Design**: Deterministic rule engine handles latency-critical perimeter rules (`00:00–05:00` loitering, fence breach, repeat entry counts) with zero hallucination, while an explicit step-bounded Python state machine (`max_steps=4`) + optional Gemini Flash synthesis (with deterministic offline fallback) synthesizes cross-frame situational awareness, recommendations, 1-sentence summary, and Q&A.
