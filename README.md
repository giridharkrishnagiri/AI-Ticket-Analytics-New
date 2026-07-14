# AI Ticket Analytics (single-table scope redesign)

A rebuild of the AMS Ticket Analytics platform on a simplified, single-table data model.
The major change from the original project: **out-of-scope tickets are no longer stored in a
separate table.** Every record lives in one table per record type with an `is_in_scope`
flag (shown as Yes/No), and scope is driven by an editable, per-assignment-group scope list.

This repository is built in MVP increments:

- **MVP1 (done): database foundation, Upload Center, system health check.**
- **MVP2 (done): file ingestion into `ticket_raw_rows` + data-integrity checks with SQL verification.**
- MVP3: CMDB/Application Inventory + assignment-group scope + V3 normalization, then Overview + Applications dashboards (live + offline).
- MVP4: Volumetrics dashboards (live + offline).
- MVP5: Maintenance with online assignment-group scope editing.

## Ingestion & data integrity (MVP2)

After uploading files to a batch, select the batch in the Upload Center and either
**Ingest All Files** or ingest each file individually. Ingestion streams each stored
CSV/XLSX into `ticket_raw_rows` in bounded chunks (safe for very large dumps) and tracks
progress in `ingestion_jobs`.

Then click **Run Integrity Checks** to see:

- Validation summary — total raw rows, rows-per-file, missing ticket IDs, missing created
  dates, duplicate ticket numbers, exact-duplicate rows, and detected source columns.
- An integrity report (pass / warn / fail per check).
- A raw-row preview.

The same checks can be confirmed by hand in `psql` using
[`backend/sql/mvp2_integrity_checks.sql`](backend/sql/mvp2_integrity_checks.sql).

## Technology Stack

- Backend: Python 3.12, FastAPI, SQLAlchemy 2.x, Alembic, PostgreSQL (managed with `uv`)
- Frontend: React 18, TypeScript, Vite
- Local filesystem storage for uploaded files and exports

## Ports (distinct from the original project)

- Backend API: `http://127.0.0.1:8010`
- Frontend: `http://127.0.0.1:5180`

## Prerequisites (Windows)

Python 3.12, `uv`, Node.js 20+, PostgreSQL 15+.

## Database setup

The app uses a dedicated database named `ams_ticket_intelligence_new`. Create it once with a
PostgreSQL superuser (adjust user/host as needed):

```powershell
createdb -U postgres ams_ticket_intelligence_new
```

Or from `psql`:

```sql
CREATE DATABASE ams_ticket_intelligence_new;
GRANT ALL PRIVILEGES ON DATABASE ams_ticket_intelligence_new TO ams_user;
```

Copy the environment example and adjust credentials:

```powershell
copy backend\.env.example backend\.env
```

Run migrations and seed a default client/project:

```powershell
cd backend
set UV_CACHE_DIR=%CD%\.uv-cache
uv sync --dev
uv run alembic upgrade head
uv run python -m app.db.seed
```

The seed prints a Project ID to use in the Upload Center.

## Run the backend

```powershell
.\run_backend.bat
```

- Health ping: `http://127.0.0.1:8010/api/health/ping`
- Full health: `http://127.0.0.1:8010/api/health`
- API docs: `http://127.0.0.1:8010/api/docs`

## Run the frontend

```powershell
.\run_frontend.bat
```

Open `http://127.0.0.1:5180`. The Upload Center lets you pick a customer/project, choose a
ticket type, enter a batch name, and upload one or more CSV/XLSX files. Each file becomes its
own upload batch named `"<file name> - <batch name>"`, so every file is an independently
re-processable unit. Uploaded batches are listed with Active / History / All views.

## Development checks

Backend:

```powershell
cd backend
uv run ruff check .
uv run pytest
```

Frontend:

```powershell
cd frontend
npm.cmd install
npm.cmd run typecheck
npm.cmd run build
```
