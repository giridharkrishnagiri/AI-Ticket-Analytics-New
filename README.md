# AI Ticket Analytics (single-table scope redesign)

A rebuild of the AMS Ticket Analytics platform on a simplified, single-table data model.
The major change from the original project: **out-of-scope tickets are no longer stored in a
separate table.** Every record lives in one table per record type with an `is_in_scope`
flag (shown as Yes/No), and scope is driven by an editable, per-assignment-group scope list.

This repository is built in MVP increments:

- **MVP1 (current): database foundation, Upload Center, system health check.**
- MVP2: file upload + ingestion + integrity checks with SQL verification.
- MVP3: Overview + Applications dashboards (live + offline).
- MVP4: Volumetrics dashboards (live + offline).
- MVP5: Maintenance with online assignment-group scope editing.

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
ticket type and period, name a batch, and upload one or more CSV/XLSX files. Uploaded batches
are listed with Active / History / All views.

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
