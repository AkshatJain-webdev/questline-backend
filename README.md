# Questline Backend

FastAPI and MongoDB API for Questline, a personal goal tracker built as skill trees. The web app lives in [questline-frontend](https://github.com/AkshatJain-webdev/questline-frontend).

## Getting started

You need [uv](https://docs.astral.sh/uv/) and MongoDB running on port 27017.

```bash
uv venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
uv sync --dev
cp .env.example .env    # then set SECRETS_ENCRYPTION_KEY in it
uvicorn app.main:app --reload
```

The API runs at <http://localhost:8000>, with interactive docs at <http://localhost:8000/docs>.

## Replica set

Accepting a changeset applies all its changes in one transaction, and MongoDB only runs transactions on a replica set. A single member is enough. Everything else works on a standalone server; accepting a changeset there fails with a message pointing here.

Docker Compose already starts Mongo as a replica set. For a locally installed MongoDB, do this once. Your existing data is kept.

1. Add this to `mongod.cfg` (on Windows: `C:\Program Files\MongoDB\Server\<version>\bin\mongod.cfg`):

   ```yaml
   replication:
     replSetName: rs0
   ```

2. Restart MongoDB. On Windows, in an administrator PowerShell: `Restart-Service MongoDB`.

3. Initiate the set, from [mongosh](https://www.mongodb.com/try/download/shell):

   ```bash
   mongosh --eval 'rs.initiate({_id: "rs0", members: [{_id: 0, host: "localhost:27017"}]})'
   ```

`mongosh --eval 'rs.status().ok'` prints `1` once it's done. The default `MONGO_URI` keeps working.

## Accounts

Anyone can sign up in the web app, but an account can only log in once a superadmin approves it on the Users page. Each person only ever sees their own data.

Make the first superadmin from the command line, after signing up:

```bash
python -m scripts.make_superadmin you@example.com
```

It also gives that account all data from before accounts existed, and running it again is harmless.

There is no email service yet, so a forgotten password is reset with a script. It asks for the new password and logs the account out everywhere:

```bash
python -m scripts.reset_password someone@example.com
```

## Seed the database

Load the starter roadmap into an account. **This deletes that account's goals, nodes, prerequisites, work sessions, questions and tests first:**

```bash
python -m scripts.seed you@example.com
```

## Migrating existing data

After pulling a change that reshapes stored documents, run its migration once. It only touches documents still in the old shape, so running it again is harmless:

```bash
python -m scripts.migrate_nested_fields
```

Data from before accounts belongs to nobody, so it stays hidden until [`make_superadmin`](#accounts) assigns it.

## MCP server

The app serves an MCP server, so an AI agent can read your goals, ask what to work on next and propose changes. Proposals arrive on the Changesets page and change nothing until you accept them.

It can also match an interview's job description to your nodes by meaning, which the app itself only does by tags and titles. Those matches are saved directly, without a changeset.

Each user has their own secret address, `/mcp/<secret>`, created in Settings under Assistant address. To use it from Claude Code while the backend runs locally:

```bash
claude mcp add --transport http questline <your address>
```

### Morning message

With Questline added to Claude as a connector (see [Deploy](#deploy)), create a scheduled task there with this prompt. Replace 330 with how many minutes your clock is ahead of UTC:

> Call `get_daily_brief` on the Questline connector with `utc_offset_minutes` 330. Write me a message of at most 6 lines: the most neglected goal and one node for it, reviews due, and one low-energy option. No pep talk.

## GitHub commits

A push to GitHub can attach its commits to nodes as evidence. Name the node by its slug in the commit message:

- `[ql:mc-typeahead-01]` attaches the commit to that node.
- `[ql:mc-typeahead-01 done]` also ends the timer running on that node, as done. A node that still needs its test keeps its timer.

To set it up once the backend is deployed, create a secret in Settings under GitHub webhook. Then, in the repository on GitHub, open Settings > Webhooks > Add webhook:

- Payload URL: the one shown in Settings
- Content type: `application/json`
- Secret: the one from Settings
- Events: just the push event

Each delivery's response on that page lists the nodes it attached commits to and any slugs it didn't recognise.

## Tests and the API key

The app never uses an API key of its own. A user who saves their Claude API key in Settings gets questions written, explain answers graded and big nodes split in the app, by the Claude model they choose there and within a monthly cap. Without a key, their assistant connected over MCP (Claude, ChatGPT, Copilot or any MCP client) writes questions with `add_questions` and grades answers with `list_ungraded_answers` and `grade_answers`. The saved key is stored encrypted in the database and never sent to the browser.

The models and their prices are listed in `app/llm/catalog.py`. Update the prices there when they change; they are only used to estimate spend.

Claude is the only provider for now, but settings, keys and logged calls are all stored by provider. To add another, add it to `LlmProvider` and `LLM_PROVIDERS` in the catalog, and its adapter to `ADAPTERS` in `app/llm/client.py`. Existing data stays as it is.

## Deploy

The `Dockerfile` runs on any container host and listens on the `PORT` it's given (8000 by default). The database must be a replica set; a MongoDB Atlas cluster already is one. Set:

- `MONGO_URI`: the database's connection string.
- `SECRETS_ENCRYPTION_KEY`: see [Configuration](#configuration). Use a different one from your local key, and keep a copy.
- `FORWARDED_ALLOW_IPS`: the address of the host's proxy, so limits on log-ins and sign-ups count each visitor and not the proxy. Uvicorn reads it. `*` trusts every sender, which lets a visitor fake their address; the limits per email and in total still hold.
- `CORS_ALLOWED_ORIGINS`: the web app's URL, e.g. `["https://questline.example.com"]`.
- `MCP_ALLOWED_HOSTS`: the backend's public host name, e.g. `["questline-api.example.com"]`.

Run it as one process, since those limits are counted in memory. Then sign up and run `make_superadmin` against the deployed database.

To add it to Claude as a connector, use your address from Settings. The secret is part of the address, so it also appears in the server's access log.

## Docker

```bash
docker compose up --build
docker compose run --rm backend python -m scripts.make_superadmin you@example.com
```

Compose reads `.env` too, except `MONGO_URI`, which it points at its own MongoDB.

## Configuration

Set these in the environment or in the git-ignored `.env` file (start from `.env.example`). They are loaded into `settings` in `app/config.py`, under the same names. Only `SECRETS_ENCRYPTION_KEY` has no default.

| Variable | Default | Purpose |
| --- | --- | --- |
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGO_DB_NAME` | `questline` | Database name |
| `CORS_ALLOWED_ORIGINS` | `["http://localhost:3000"]` | Web app origins allowed to call the API, as a JSON list |
| `SECRETS_ENCRYPTION_KEY` | none, required | Encrypts saved API keys and webhook secrets. Make one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. If it's lost or changed, everyone has to save theirs again. |
| `MCP_ALLOWED_HOSTS` | `["127.0.0.1:*", "localhost:*", "[::1]:*"]` | `Host` headers MCP accepts, as a JSON list; add the deploy's public host name |
