# Contributing

This guide covers local setup, tests, and pull request checks for the FlytBase Drone Security Analyst repository.

## Set up your environment

1. Clone the repository and enter the project directory.
   ```bash
   git clone https://github.com/Abhishek30007/flytbase-drone-security-analyst.git
   cd flytbase-drone-security-analyst
   ```
2. Create a Python 3.11 virtual environment and install dependencies.
   ```bash
   uv venv .venv
   uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
   ```
3. Copy `.env.example` to `.env` if you want to enable cloud vision APIs. Leave keys empty for deterministic offline mode.

## Follow the test-first workflow

1. Write a failing test under `tests/` mapped to a business rule (`BR-1` through `BR-7`).
2. Write the minimal change under `backend/app/` to make the test pass.
3. Refactor without changing behavior. Add a docstring to every new module, class, and public function.

## Run local checks before you commit

```bash
node --check backend/static/app.js
.venv/bin/ruff format --check backend api tests
.venv/bin/ruff check backend api tests
.venv/bin/mypy backend/app
.venv/bin/pytest -v
```

## Write conventional commits

Use the format `<type>(<scope>): <imperative summary>` with a header of 72 characters or fewer. Valid types are `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`, `build`, and `perf`. Do not commit `.env`, SQLite `.db` files, or API keys.
