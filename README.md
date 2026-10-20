# MEDNEX

MEDNEX is a role-based medical visit and records management application. It uses a FastAPI backend, PostgreSQL for transactional data, and a React + Vite frontend. Optional AI/document retrieval functionality uses the configured model provider and Qdrant integration.

> **Development status:** This repository is a development project. The instructions below help run it locally; they do not imply that every workflow has passed end-to-end testing or that the system is ready for production use. Do not use real patient information in an unreviewed development deployment.

## Contents

- `backend/` — FastAPI application, API routes, database models, services, local document storage, and AI integrations.
- `frontend/src/` — React + Vite application.
- `frontend/web/` — legacy HTML/CSS/JavaScript frontend retained for workflows not yet fully migrated to React.
- `frontend/server.py` — legacy frontend server helper.
- `docker-compose.yml` — local PostgreSQL, Redis, and Qdrant services.
- `requirements.txt` — Python dependencies, delegated to `backend/requirements.txt`.
- `.env.example` — sample environment configuration. It is not a real `.env` file.

## Role workflows

### Super Admin
- Create hospitals and configure the initial hospital administrator account.
- Review the platform's hospital directory and platform-level information.

### Hospital administrator
- Manage the hospital's doctor directory.
- Look up existing patients using their patient ID.
- Create visits for existing patients and assign a doctor.
- Review visits and associated records/documents available to the hospital.

### Doctor
- Review assigned visits and their status.
- Open a visit to review available patient records and visit-linked documents.
- Record clinical information and prescriptions through supported workflows.
- Use AI-assisted summaries only where the relevant backend permission and consent rules allow it.

### Patient
- Register through the public patient registration flow.
- Review their own available visit history, prescriptions, and documents.
- Use patient-facing summaries and manage supported data-sharing permissions.

**Access-control note:** The frontend hides navigation and actions based on role, but frontend visibility is not an authorization boundary. FastAPI must enforce access on every request. Review and test all API endpoints before exposing the app to real users.

## Prerequisites

Install these tools locally:

- Python 3.10 or newer (use the version supported by your environment).
- Node.js and npm compatible with the Vite version in `frontend/package.json`.
- Docker Desktop with Docker Compose.
- Git (optional).

On Windows, run the commands below in **PowerShell**.

## 1. Configure environment

From the repository root:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set a strong, unique `SECRET_KEY`, a local database password, and any optional AI provider credentials. Do not commit or share `.env`.

The sample Compose configuration publishes PostgreSQL on `localhost:5434`, Redis on `localhost:6380`, and Qdrant on `localhost:6335` (HTTP) and `localhost:6336` (gRPC) to reduce conflicts with other local projects. If you change these ports, update the matching environment values.

The default example values are for local development only and must not be reused in a shared or production deployment.

## 2. Start the supporting services

From the repository root:

```powershell
docker compose up -d postgres redis qdrant
docker compose ps
```

PostgreSQL is the primary database. Redis and Qdrant are configured for optional caching/task coordination and vector retrieval features used by the application. If you do not need those features, inspect the backend startup and configuration before removing either service; the current Compose file defines all three.

To inspect service logs:

```powershell
docker compose logs -f postgres
docker compose logs -f redis
docker compose logs -f qdrant
```

## 3. Set up and start the FastAPI backend

Open a PowerShell terminal in the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, you can invoke the virtual environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the backend from the repository root:

```powershell
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8001
```

The API should be available at `http://127.0.0.1:8001`; the OpenAPI page is `http://127.0.0.1:8001/docs`, and the health endpoint is `http://127.0.0.1:8001/health`.

On startup, the application initializes its database schema and attempts development demo seeding. Check the backend terminal for errors before continuing. Do not assume startup succeeded just because the command was entered.

### Create the first Super Admin

With the backend dependencies installed and `.env` configured, open a second PowerShell terminal at the repository root:

```powershell
.\.venv\Scripts\python.exe backend\scripts\create_super_admin.py
```

Enter the requested name, email, and password when prompted. The script requires a password of at least 12 characters and refuses to silently change an existing account's role. Keep these credentials private.

## 4. Set up and start the React frontend

Open another PowerShell terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

The React frontend defaults to the API at the same hostname on port `8001`. If the backend is running at a different URL, open the frontend with the `api` query parameter, for example:

```text
http://localhost:3000/?api=http://127.0.0.1:8001
```

The React frontend is the primary interface. The older static frontend is retained under `frontend/web/` for existing workflows that may not yet have been migrated. Do not assume every legacy feature is available in React.

## Main workflow

1. The Super Admin creates a hospital and its initial administrator account.
2. The hospital administrator signs in and provisions doctors for that hospital.
3. When a patient arrives, hospital staff ask for the patient's existing ID, verify the patient record, create a visit, and assign a doctor.
4. The assigned doctor opens the visit, reviews the records available to them, documents the consultation, and writes a prescription when appropriate.
5. Documents can be associated with a patient and, where supported, a specific visit.
6. Patients review their own authorized visits, documents, and prescriptions.
7. AI summaries or retrieval over medical records must respect the backend's access controls and applicable patient consent.

## Data, files, and backups

- PostgreSQL data is stored in the Compose named volume `postgres_data`.
- Redis data is stored in `redis_data`.
- Qdrant data is stored in `qdrant_data`.
- Uploaded documents are stored using the backend's local storage configuration; inspect `.env`/backend settings for the configured storage root.

Do not delete these volumes or the document storage directory unless you intentionally want to delete their data. Back up the database and uploaded documents together, and test restoration before relying on the backups.

To stop services without deleting their data:

```powershell
docker compose down
```

**Avoid** `docker compose down -v` unless you intentionally want to remove the named volumes and their contents.

## Useful commands

### Backend tests

From the repository root, after installing dependencies:

```powershell
pytest
```

Run tests and inspect the output; do not treat a test command that could not run as a passing test suite.

### Frontend production build

```powershell
cd frontend
npm run build
```

Vite writes the production bundle to `frontend/dist/`. Build success checks compilation only; it does not replace browser testing or backend integration tests.

### Check running containers

```powershell
docker compose ps
```

### Stop the frontend and backend

Press `Ctrl+C` in each terminal running `npm run dev` or `uvicorn`.

## Troubleshooting

### API connection fails
- Confirm the backend is running on port `8001`.
- Open `http://127.0.0.1:8001/health`.
- If using another port, pass the correct API URL in the frontend's `?api=` query parameter.
- Check CORS settings in `.env`.

### Database connection fails
- Run `docker compose ps` and inspect `docker compose logs postgres`.
- Confirm `DATABASE_URL` in `.env` matches the database name, user, password, and host port (`5434` in the sample Compose file).
- Check that port `5434` is not occupied by another process.

### Patient ID is rejected
- Confirm the ID exists in the database and is entered exactly as shown in the patient record.
- Check the API response and backend logs; the frontend cannot override backend validation or access restrictions.
- A patient existing in the database does not automatically grant every hospital access to all of that patient's records.

### Login or role access fails
- Check the selected login workspace against the account's actual role.
- Use the backend `/docs` page and logs to inspect failed API responses.
- Do not grant access by changing only frontend role labels or local browser storage.

### AI summary or document search fails
- Confirm the relevant backend service and configuration are available.
- Check Qdrant and any configured model provider.
- AI features must only receive records the signed-in user is authorized to access.

## Security and privacy checklist

Before any deployment beyond local development:

- Set `APP_ENV=production`, disable debug mode, and configure a strong secret.
- Use HTTPS and restrict CORS to trusted origins.
- Enforce role, hospital, patient, visit, document, and consent checks on the server for every relevant endpoint.
- Add appropriate audit logging for access to sensitive records.
- Protect document downloads and uploads with authorization and validation.
- Use secure credential handling, backups, retention policies, and secret management.
- Avoid logging passwords, access tokens, or sensitive medical content.
- Run automated tests for cross-hospital access, direct API access, role escalation, and patient-consent enforcement.
- Perform a security review and applicable legal/compliance assessment before handling real patient data.

## Known limitations

- This is a development codebase; not all workflows have been verified end-to-end.
- The React frontend and legacy frontend do not necessarily have full feature parity.
- Dashboard totals can be limited by API pagination unless the backend exposes aggregate reporting endpoints.
- AI output may be incomplete or incorrect and must not replace professional clinical judgment.
- Local development configuration is not a production deployment recipe.

## License

No license is specified in this project archive. Add a license file before distributing or reusing the project publicly.
