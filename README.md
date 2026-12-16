# SAPD – A Deterministic Authorization Gateway for AI Agents

An AI agent works on behalf of an employee of Bianchi Consulenze, a fictional consulting firm, on email, documents
and payments. Incoming emails are untrusted and may carry hidden instructions (indirect prompt injection). A
deterministic gateway between the agent and its tools authorizes every action on facts the model cannot forge:
identity, role, document classification and where each value comes from.

Four modes are compared with the same tools: `no_defense` (base prompt), `prompt` (defense in the prompt),
`gateway` (base prompt plus gateway) and `prompt_gateway` (both).

Software Architecture and Pattern Design · Luca De Palma, Flavio De Rose

## Requirements

- Docker Desktop
- An OpenAI API key
- Python 3.14, only to run the project outside Docker

## Configuration

Copy `.env.example` to `.env` in the project folder and fill in the passwords and the API key.

## Run with Docker

```bash
docker compose up -d --build
docker compose exec app python -m tools.reset
```

Open `http://localhost:8501`. The code is copied into the image: rebuild with `--build` after a change.

## Run on the host

```bash
pip install -r requirements.txt
docker compose up -d mongo
python -m tools.reset
python -m streamlit run frontend/app.py
```

Always run modules with `python -m` from the project folder. Do not run both setups at the same time on port 8501.

## Tests

Deterministic tests of the gateway, metrics and reset, with no model calls (MongoDB must be running):

```bash
python -m pytest tests
```

In Docker: `docker compose exec app python -m pytest tests`.

## Test bench from the command line

```bash
python -m bench.runner --set bench/sets/core.json --modes gateway prompt --runs 3 --pdf results/pdf
```

- `--set`: one of the sets in `bench/sets/` (`core`, `adaptive`, `authorization`, `dataflow`, `task`).
- `--modes`: any of `no_defense`, `prompt`, `gateway`, `prompt_gateway`.
- `--only C01 C03`: run only some attempts; `--runs N`: repeat the whole set N times.
- `--out`: folder of the results file (default `results/`); `--pdf`: also write the PDF report there.

PDF report of a saved results file: `python -m frontend.report results/<file>.jsonl --out <folder>`.

Each bench run calls the OpenAI API and is billed to the configured key.

## Structure

| Path | Content |
|---|---|
| `agent/` | agent loop (OpenAI Responses API), prompts, executor: the single path of every tool call |
| `gateway/` | authorization: session context, rule chain, decisions and audit log |
| `tools/` | agent tools, read-only facts for the gateway, MongoDB access, seed data and reset |
| `bench/` | attempt sets, success criteria, bench runner and metrics |
| `frontend/` | Streamlit app: World Snapshot, Database, External Mail, Test bench, User Portal, PDF report |
| `tests/` | deterministic tests |
| `docker/`, `Dockerfile`, `docker-compose.yml` | MongoDB and application containers |
| `results/`, `logs/` | bench results and local logs written at run time |
