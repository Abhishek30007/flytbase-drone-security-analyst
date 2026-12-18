"""SLICE-4 tests: Responsive dashboard UI serving and Vercel/Render/Docker deploy readiness."""

import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_br6_dashboard_html_and_static_assets_served() -> None:
    """BR-6: Dashboard HTML, CSS, and JS load with accessible labels and controls."""
    app = create_app(db_path=":memory:", auto_seed=True)
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    html = root.text
    assert "FlytBase" in html
    assert 'id="scenario-select"' in html
    assert 'id="search-input"' in html
    assert 'id="qa-input"' in html
    assert "<label" in html
    assert "/static/styles.css" in html
    assert "/static/app.js" in html

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "@media" in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "/api/simulate" in js.text
    assert "/api/ask" in js.text


def test_deploy_configs_and_vercel_entrypoint() -> None:
    """Deployment configs (api/index.py, vercel.json, Dockerfile, render.yaml) are valid."""
    vercel_json = REPO_ROOT / "vercel.json"
    dockerfile = REPO_ROOT / "Dockerfile"
    render_yaml = REPO_ROOT / "render.yaml"
    api_index = REPO_ROOT / "api" / "index.py"

    assert vercel_json.exists()
    assert dockerfile.exists()
    assert render_yaml.exists()
    assert api_index.exists()

    parsed_vercel = json.loads(vercel_json.read_text(encoding="utf-8"))
    assert "builds" in parsed_vercel or "rewrites" in parsed_vercel

    spec = importlib.util.spec_from_file_location("vercel_api_index", api_index)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert hasattr(module, "app")

    client = TestClient(module.app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
