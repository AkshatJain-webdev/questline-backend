# Questline Backend

FastAPI + MongoDB backend for Questline, a personal goal tracker built as skill trees.

## Architecture rules

- **Routers (`app/api/`) handle HTTP only** — request parsing, response shaping, status codes. No business logic.
- **Business logic lives in `app/services/`.** Routers, the MCP server (`app/mcp/`, from M5) and scheduled jobs all call services — never the DB directly.
- **`app/algorithms/` is pure.** No DB access, no I/O. Picker, bandit, forecast, calibration, unlock, readiness — all plain functions, with any randomness passed in via an `rng` parameter so results are reproducible.
- **Validation is Pydantic v2 models in `app/models/`.** No Mongo-level `$jsonSchema` validators.
- **Only models touch the database.** `db[collection]` calls live in `app/models/` (in practice `AppDBModel` in `base.py`), plus index setup in `app/db.py`, and nowhere else. `AppDBModel` gives every model generic methods (`get`, `find`, `find_one`, `distinct`, `insert`, `replace`, `update`, `delete`, `delete_many`), and services pass their own filters, e.g. `Node.find({"status": NodeStatus.OPEN})`. A model gets a named query method only when the same query is reused across call sites or encodes a rule about the data (`Prerequisite.list_dependent_ids`, `WorkSession.get_active`).
- **Every document belongs to a user.** `AppDBModel` adds the current user's id (`current_user_id` in `app/db.py`) to every query and write, and raises an error when there is none, so services never filter by user. Only `User` and `LoginToken` opt out, with `HAS_OWNER = False`. Indexes on owned collections start with `user_id`.
- **LLM calls are provider-neutral.** Services call `complete_json` in `app/llm/client.py`, which uses the user's chosen provider, model and key. Provider SDKs are imported only in that provider's adapter, and models and prices live only in `app/llm/catalog.py`.
- **LLM output (from M6 onward) is always schema-validated** before it touches the DB.
- **All configuration lives in `app/config.py`.** Each environment variable is a typed field on `Settings` with the same uppercase name (with a default when a safe local one exists), and code reads it as e.g. `settings.MONGO_URI` after `from app.config import settings`. Never call `os.environ` / `os.getenv` anywhere else. A new variable means a new field there, never a direct env lookup at the call site. Local overrides go in a git-ignored `.env` at the repo root; list new variables in `.env.example` too.

## Working style

- One milestone at a time, scoped by its own `TASK.md` before implementation starts.
- Each implementation slice is one commit, and the app runs at every commit.
- **No tests.** Don't write tests or add test tooling (pytest, test clients, fixtures) to this repo. Verify changes by running the app and exercising it directly.
