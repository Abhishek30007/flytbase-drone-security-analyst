# Test suite reference

This directory verifies the assignment business rules (`BR-1` through `BR-7`) across five vertical slice modules (`18` tests total).

## Traceability matrix

| File | Business rules | Tests | What is verified |
| --- | --- | --- | --- |
| `test_slice1_models_and_index.py` | `BR-1`, `BR-4` | 4 | Schema validation, invalid telemetry rejection, FTS5 truck search under `50 ms`, alert persistence, and repeat entity counts. |
| `test_slice2_agent_and_guard.py` | `BR-2`, `BR-3`, `BR-5`, `BR-6` | 4 | Prompt-injection stripping, XML tag escaping, vehicle normalization, midnight loitering and battery alerts, and bounded Q&A. |
| `test_slice3_api_and_scenarios.py` | `BR-1` to `BR-7` | 3 | Preset simulation endpoints, custom ingest with truck search, `422` validation errors, and `404` unknown scenario handling. |
| `test_slice4_dashboard_and_deploy.py` | `BR-6` | 2 | Dashboard HTML, CSS, JS, accessible labels, `vercel.json`, `Dockerfile`, `render.yaml`, and `api/index.py` import check. |
| `test_slice5_vision_and_langgraph.py` | `BR-1`, `BR-2`, `BR-4`, `BR-5`, `BR-6` | 5 | OpenCV motion and lighting metrics, `cv2.VideoWriter` and `cv2.VideoCapture` MP4 round-trip, image and video uploads, JPEG serving, and LangChain `@tool` calls. |

## Run tests

```bash
.venv/bin/pytest -v
```
