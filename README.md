# Advanced Engineering Team

**A multi-agent CrewAI software engineering squad that turns plain-English specs into a design doc, Python module, Gradio UI, and unit tests—validated in a hardened Docker sandbox with AST/test gates and Langfuse OTEL tracing.**

[![CI](https://github.com/yousefattaff/advanced_engineering_team/actions/workflows/ci.yml/badge.svg)](https://github.com/yousefattaff/advanced_engineering_team/actions/workflows/ci.yml)
![Python 3.10-3.12](https://img.shields.io/badge/Python-3.10--3.12-3776AB?logo=python&logoColor=white)
![CrewAI](https://img.shields.io/badge/Orchestration-CrewAI-FF5A50)
![Groq](https://img.shields.io/badge/Models-Groq%20%2F%20OpenRouter-F55036)
![Docker](https://img.shields.io/badge/Sandbox-Docker-2496ED?logo=docker&logoColor=white)
![Langfuse](https://img.shields.io/badge/Observability-Langfuse%20OTEL-191919)

---

## Why I built it

Most multi-agent coding demos run every agent on one paid model, trust whatever markdown the LLM outputs, and execute generated Python unsafely on the host (or inside an unrestricted container). I built **Advanced Engineering Team** to make the pipeline practical, verifiable, and safe:

1. Each of the four roles (**Engineering Lead**, **Backend**, **Frontend**, **QA**) routes to its own configurable LLM via `.env`, splitting Groq free-tier rate-limit pools cleanly.
2. Code validation runs inside a **network-disabled, resource-capped Docker sandbox** with read-only access to the generated workspace so `test_<module>.py` can actually import `<module>.py`.
3. Every run finishes with **post-generation AST syntax verification**, optional local `unittest` execution (`--run-tests`), and a structured `run_report.json`.

I am **Yousef Alsayed**. This repository started as a contribution to Ed Donner's *Master AI Agentic Engineering* course and was hardened for production reliability, security, and CI verification.

---

## Architecture

```mermaid
flowchart LR
    CLI["CLI / stdin Spec<br/>(main.py)"] --> Lead["1. Engineering Lead<br/>design_task"]
    Lead --> Backend["2. Backend Engineer<br/>code_task"]
    Backend --> Frontend["3. Frontend Engineer<br/>frontend_task"]
    Backend --> QA["4. QA Engineer<br/>test_task"]
    Backend --> Sandbox["Hardened DockerCodeExecutor<br/>(--network=none, ro /workspace)"]
    QA --> Sandbox
    Frontend --> Post["Post-Process & Verify<br/>(strip think/fences, ast.parse, unittest)"]
    QA --> Post
    Post --> Out[("output/<br/>design.md, module.py, app.py, test_*.py, run_report.json")]
    CLI -. "task_callback + LiteLLM OTEL" .-> Trace["RunTracer + Optional Langfuse"]
```

---

## Per-role model routing

Each agent reads its `<provider>/<model>` string from `.env`, keeping rate limits isolated across Groq models (or mixing in OpenRouter/OpenAI/Anthropic):

| Role | Environment Variable | Default Model | Responsibility |
| :--- | :--- | :--- | :--- |
| `engineering_lead` | `ENG_LEAD_MODEL` | `groq/llama-3.3-70b-versatile` | Produces `{module_stem}_design.md` |
| `backend_engineer` | `BACKEND_ENGINEER_MODEL` | `groq/qwen/qwen3-32b` | Implements `{module_name}` & runs sandbox checks |
| `frontend_engineer` | `FRONTEND_ENGINEER_MODEL` | `groq/meta-llama/llama-4-scout-17b-16e-instruct` | Builds interactive Gradio `app.py` |
| `test_engineer` | `TEST_ENGINEER_MODEL` | `groq/llama-3.3-70b-versatile` | Writes & runs `test_{module_name}` |

---

## Engineering & security decisions

- **Sandboxed Docker execution (`DockerCodeExecutor`):** Runs with `--network=none`, `--memory=256m`, `--cpus=1`, `--pids-limit=64`, `--cap-drop=ALL`, and `--security-opt=no-new-privileges`. When no third-party packages are needed, it skips `docker build` completely and mounts `/work:ro` onto `python:3.12-slim`. When `libraries` are requested, package specs are validated against an allowlist regex before building a unique tagged image (`crew-exec-<uuid>`) that is removed in `finally`.
- **Read-only workspace mount:** Mounts `--output-dir` at `/workspace:ro` with `PYTHONPATH=/workspace` so the QA agent's test script can import the backend module inside the container.
- **Domain-agnostic task templates (`tasks.yaml`):** Custom `--requirements` specs (e.g., `TodoList`, `InventoryManager`) never get polluted by hardcoded trading-simulator instructions—the trading spec lives strictly in `DEFAULT_REQUIREMENTS` inside `main.py`.
- **Real Langfuse OTEL + `RunTracer`:** Registers LiteLLM's `langfuse_otel` callbacks when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set (and `langfuse` is installed), while `RunTracer` attaches to CrewAI's `task_callback` to log per-task durations into `run_report.json`.
- **Deterministic post-processing & AST gate (`postprocess.py`):** Strips `<think>` blocks and markdown fences (preferring ```python over longer prose/markdown blocks), rejects path-traversal module names (`../`), runs `ast.parse` on every `.py` artifact, and optionally runs `unittest discover` via `--run-tests`.
- **Non-overriding env loading:** `load_dotenv(override=False)` is called explicitly in the CLI so shell/CI environment variables always take precedence over `.env`.

---

## Quickstart

### Prerequisites

- Python `3.10` – `3.12`
- [`uv`](https://docs.astral.sh/uv/)
- Docker Desktop (required only when agents execute code inside the container)
- A `GROQ_API_KEY` from [Groq Console](https://console.groq.com/)

### Install

```bash
uv sync --all-groups
cp .env.example .env
# Add your GROQ_API_KEY in .env
```

Optional Langfuse observability extra:

```bash
uv sync --extra observability --all-groups
```

---

## CLI usage

Run preflight checks (zero LLM calls):

```bash
uv run advanced-engineering-team --check
```

Preview resolved paths, module stem, and configured models without calling LLMs:

```bash
uv run advanced-engineering-team --dry-run --module todo.py --class-name TodoList --requirements "Build a todo manager"
```

Run the default trading-simulator spec and verify generated tests locally:

```bash
uv run advanced-engineering-team --run-tests
```

Run a custom project into a dedicated output folder (or pipe requirements from stdin):

```bash
echo "Build a rate-limited URL shortener in memory" | uv run advanced-engineering-team \
  --module shortener.py \
  --class-name URLShortener \
  --output-dir output/shortener \
  --run-tests
```

### Generated artifacts (`--output-dir`)

- `<module_stem>_design.md` — Architecture & method signatures from the Engineering Lead
- `<module_name>` — Implemented Python module from the Backend Engineer
- `app.py` — Gradio demo from the Frontend Engineer
- `test_<module_name>` — `unittest` suite from the QA Engineer
- `run_report.json` — Per-task timings, cleaned file list, AST verification results, and test status

---

## Configuration & optional Langfuse

| Variable | Required | Default / Example | Purpose |
| :--- | :--- | :--- | :--- |
| `GROQ_API_KEY` | Yes (for Groq roles) | `gsk_...` | Groq API credential |
| `OPENROUTER_API_KEY` | Optional | `sk-or-...` | Used if any role uses `openrouter/...` |
| `ENG_LEAD_MODEL` | Yes | `groq/llama-3.3-70b-versatile` | Engineering Lead model |
| `BACKEND_ENGINEER_MODEL` | Yes | `groq/qwen/qwen3-32b` | Backend Engineer model |
| `FRONTEND_ENGINEER_MODEL` | Yes | `groq/meta-llama/llama-4-scout-17b-16e-instruct` | Frontend Engineer model |
| `TEST_ENGINEER_MODEL` | Yes | `groq/llama-3.3-70b-versatile` | QA Engineer model |
| `LANGFUSE_PUBLIC_KEY` | Optional | `pk-...` | Enables LiteLLM `langfuse_otel` tracing |
| `LANGFUSE_SECRET_KEY` | Optional | `sk-...` | Enables LiteLLM `langfuse_otel` tracing |
| `LANGFUSE_HOST` | Optional | `https://cloud.langfuse.com` | Langfuse host URL |

---

## Project layout

```text
advanced_engineering_team/
├── .github/workflows/ci.yml
├── .env.example
├── pyproject.toml
├── src/advanced_engineering_team/
│   ├── main.py                  # CLI (--check, --dry-run, --run-tests, --output-dir)
│   ├── crew.py                  # @CrewBase sequential 4-agent crew + build_crew()
│   ├── postprocess.py           # Code extraction, path validation, ast.parse, unittest, run_report.json
│   ├── observability.py         # RunTracer task_callback + LiteLLM langfuse_otel setup
│   ├── config/
│   │   ├── agents.yaml          # Role definitions
│   │   └── tasks.yaml           # Domain-agnostic task templates
│   ├── llm/
│   │   ├── config.py            # Role-to-model mapping & preflight validation
│   │   └── factory.py           # CrewAI LLM instantiation
│   └── tools/
│       └── docker_executor.py   # Hardened DockerCodeExecutor + pip spec validation
└── tests/                       # Unit, CrewAI wiring, Docker sandbox, and CLI tests
```

---

## Testing & CI

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff lint, Ruff format checks, and the full offline `pytest` suite on every push and pull request.

---

## Limitations & roadmap

- **Sequential single-pass generation:** If generated unit tests fail, the pipeline reports failure in `run_report.json` and exits `1` rather than automatically looping back to fix the code.
- **Single-module focus:** Generates one primary backend module + `app.py` + `test_<module>.py`.
- **Roadmap:** Add an automatic QA-to-Backend repair loop on test failures, an offline/live evaluation harness across 5–10 reference specifications, and automated Gradio smoke startup checks inside Docker.

---

## Acknowledgements

Originally built for [Ed Donner's Master AI Agentic Engineering course](https://github.com/ed-donner/agents) and expanded by **Yousef Alsayed**.
