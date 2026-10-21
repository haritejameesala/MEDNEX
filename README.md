# MEDNEX — Clinical Workspace & Medical Records Platform

> A role-based clinical workspace for patient registration, hospital operations, clinical visits, prescriptions, document management, and permission-aware AI assistance.

**Project status:** Development  
**Primary stack:** FastAPI · React · Vite · PostgreSQL · SQLAlchemy · Qdrant · Redis  
**Default local frontend:** `http://localhost:3000`  
**Default local API:** `http://127.0.0.1:8001`

MEDNEX is a development application intended to demonstrate workflows across patients, hospitals, doctors, visits, clinical documents, and AI-assisted access to records. It is **not a certified medical device or a production-ready electronic health record system**. AI-generated content can be incomplete or incorrect and must not replace professional clinical judgment.

---

## Table of contents

- [Overview](#overview)
- [Core capabilities](#core-capabilities)
- [Roles and access model](#roles-and-access-model)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Prerequisites](#prerequisites)
- [Quick start on Windows](#quick-start-on-windows)
  - [1. Configure environment variables](#1-configure-environment-variables)
  - [2. Start infrastructure services](#2-start-infrastructure-services)
  - [3. Set up the backend](#3-set-up-the-backend)
  - [4. Create the first Super Admin](#4-create-the-first-super-admin)
  - [5. Start the frontend](#5-start-the-frontend)
- [Application URLs](#application-urls)
- [Typical workflow](#typical-workflow)
- [Documents and AI assistance](#documents-and-ai-assistance)
- [Configuration reference](#configuration-reference)
- [Testing and build](#testing-and-build)
- [Troubleshooting](#troubleshooting)
- [Data persistence and backups](#data-persistence-and-backups)
- [Security and privacy](#security-and-privacy)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

MEDNEX combines a role-aware clinical interface with a FastAPI backend and a relational data store. Its workflows are designed around a shared patient identity, hospital-specific visits, assigned clinicians, clinical documents, prescriptions, and access-controlled record review.

The React + Vite application is the primary frontend. A legacy HTML/CSS/JavaScript frontend is retained under `frontend/web/` for workflows that may not yet have been migrated to React. Feature parity between the two interfaces should not be assumed.

The backend is authoritative for authentication, authorization, patient/hospital scoping, document access, and consent-sensitive operations. Hiding an item in the frontend is not a security control.

## Core capabilities

Capabilities represented in the codebase include:

- **Authentication and role-aware navigation** for Super Admin, Hospital Admin, Doctor, and Patient accounts.
- **Hospital administration** for hospital records and initial hospital-administrator provisioning.
- **Doctor management** within hospital workflows.
- **Patient workflows** with patient identifiers and access to the signed-in patient's authorized records.
- **Visit management** for creating visits for an existing patient and assigning a doctor.
- **Clinical workflow support** for assigned visits, clinical information, and prescriptions where supported by the configured application flow.
- **Document management** for uploading, listing, downloading, and associating documents with a patient and, where supported, a visit.
- **AI-assisted record review** and document retrieval using configured model-provider and vector-search integrations.
- **Patient permission and consent workflows** where implemented by the backend.
- **Activity/audit support** for selected application actions.
- **Local development infrastructure** provided through Docker Compose.

Not every feature has been verified end-to-end. Treat the feature list as a description of intended and represented application functionality, not as a certification of production readiness.

## Roles and access model

### Super Admin

- Creates hospitals and provisions an initial Hospital Admin.
- Reviews platform-level hospital information and administration features available in the application.

### Hospital Admin

- Manages the hospital's doctor directory.
- Looks up existing patients by patient ID.
- Creates hospital visits for existing patient records and assigns a doctor.
- Reviews hospital-scoped visits and records permitted by the backend.

### Doctor

- Reviews visits assigned to the doctor.
- Accesses patient information and documents allowed by the assignment and server-side access rules.
- Records supported clinical information and prescriptions.
- Uses AI-assisted features only when the relevant access and consent requirements are satisfied.

### Patient

- Registers through the public patient registration workflow.
- Reviews their own authorized visits, documents, and prescriptions.
- Uses supported permission and AI-assistance workflows.

### Authorization principles

- A frontend role selector or navigation item does **not** grant a role.
- The backend must verify the authenticated account, role, hospital scope, patient relationship, visit assignment, document scope, and consent for every protected request.
- A patient existing in the database does not automatically make all of their records accessible to every hospital or clinician.
- Do not weaken server-side authorization to make a UI workflow work. Update the relevant tests and authorization policy together.

---

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, Vite 6, JavaScript, CSS, Lucide React |
| API | FastAPI, Uvicorn, Pydantic |
| Data access | SQLAlchemy 2, Alembic |
| Primary database | PostgreSQL 16 |
| Vector retrieval | Qdrant, sentence-transformers |
| Cache / supporting service | Redis |
| AI provider | Groq, optional through environment configuration |
| Speech-to-text | faster-whisper, local CPU configuration by default |
| Authentication | JWT-based authentication and password hashing |
| Tests | pytest, pytest-asyncio |
| Local infrastructure | Docker Compose |

Dependency versions are defined in `backend/requirements.txt` and `frontend/package.json`. The root `requirements.txt` includes the backend requirements.

---

## Repository structure

```text
MEDNEX/
├── backend/
│   ├── app/
│   │   ├── ai/                 # AI assistant and retrieval components
│   │   ├── api/                # FastAPI routers and endpoints
│   │   ├── config/             # Application configuration and logging
│   │   ├── core/               # Database, embeddings, LLM and Qdrant clients
│   │   ├── database/           # Database base and compatibility helpers
│   │   ├── models/             # SQLAlchemy models
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # Access, auth, visits, documents and workflows
│   │   ├── storage/            # Local document storage
│   │   ├── utils/              # Shared utilities
│   │   └── main.py             # FastAPI application entry point
│   ├── scripts/
│   │   └── create_super_admin.py
│   └── requirements.txt
├── frontend/
│   ├── src/                    # Primary React + Vite frontend
│   ├── web/                    # Legacy frontend
│   ├── package.json
│   └── README.md
├── docker-compose.yml          # PostgreSQL, Redis and Qdrant
├── .env.example                # Safe configuration template
├── requirements.txt            # Includes backend requirements
└── README.md
```

Exact files may vary by branch or release. Use the checked-out source as the authority when troubleshooting.

---

## Prerequisites

Install the following before starting:

- **Python 3.10 or newer**, compatible with the dependency versions in this repository.
- **Node.js and npm**, compatible with the Vite version in `frontend/package.json`.
- **Docker Desktop** with Docker Compose.
- **Git**, if you intend to clone or version-control the project.

The commands below use **Windows PowerShell**. Linux and macOS users will need to adapt virtual-environment activation and path syntax.

---

## Quick start on Windows

Run the commands from the repository root unless a step says otherwise.

### 1. Configure environment variables

Create a local `.env` file from the example:

```powershell
Copy-Item .env.example .env
```

Edit `.env`. At minimum, configure a unique database password and a strong random `SECRET_KEY`. Keep `.env` local and never commit it to Git.

The sample configuration uses these local ports:

| Service | Default address |
|---|---|
| Frontend | `http://localhost:3000` |
| FastAPI | `http://127.0.0.1:8001` |
| PostgreSQL | `localhost:5434` |
| Redis | `localhost:6380` |
| Qdrant HTTP | `localhost:6335` |
| Qdrant gRPC | `localhost:6336` |

These are development defaults. They may need to be changed if the ports are already in use. Keep the corresponding environment values and Docker Compose port mappings consistent.

### 2. Start infrastructure services

Start PostgreSQL, Redis, and Qdrant:

```powershell
docker compose up -d postgres redis qdrant
docker compose ps
```

Inspect logs if a service does not start:

```powershell
docker compose logs -f postgres
docker compose logs -f redis
docker compose logs -f qdrant
```

PostgreSQL is the primary transactional database. Redis and Qdrant support configured application features. Do not remove a service simply because the UI appears to work without it; first verify which backend paths depend on it.

### 3. Set up the backend

Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell prevents virtual-environment activation, use the environment's Python executable directly:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start FastAPI from the repository root:

```powershell
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8001
```

Keep this terminal open. Review the startup logs and confirm that the application has started without configuration or database errors.

### 4. Create the first Super Admin

With the backend dependencies installed and `.env` configured, open another PowerShell terminal at the repository root:

```powershell
.\.venv\Scripts\python.exe backend\scripts\create_super_admin.py
```

Follow the prompts to create the initial Super Admin account. The script requires a password of at least 12 characters and is designed not to silently change an existing account's role.

Store the credentials securely. Do not place them in source code, screenshots, public issues, or this README.

### 5. Start the frontend

Open another terminal at the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open:

```text
http://localhost:3000
```

The React frontend defaults to the API on port `8001`. If the API is running at another address, provide the API base URL in the frontend query string. For example:

```text
http://localhost:3000/?api=http://127.0.0.1:8001
```

The React frontend is the primary interface. The legacy frontend is retained under `frontend/web/` for workflows that may not yet have been migrated.

---

## Application URLs

When running with the default local configuration:

| Purpose | URL |
|---|---|
| React application | `http://localhost:3000` |
| API health check | `http://127.0.0.1:8001/health` |
| Interactive API documentation | `http://127.0.0.1:8001/docs` |
| OpenAPI schema | `http://127.0.0.1:8001/openapi.json` |

These URLs are based on the documented local configuration. If you change the host or port, update the URL accordingly. A URL being listed here does not by itself confirm that the service is running.

---

## Typical workflow

1. A Super Admin creates a hospital and provisions its Hospital Admin account.
2. The Hospital Admin provisions doctors for that hospital.
3. Staff locate an existing patient record using the patient's identifier.
4. Staff create a visit for that existing patient and assign the appropriate doctor.
5. The assigned doctor reviews available records and visit-linked documents.
6. The doctor records supported clinical information and prescriptions.
7. Documents are uploaded and associated with the appropriate patient and, where supported, visit.
8. The patient reviews their own authorized records and manages supported permissions.
9. AI-assisted summaries and retrieval operate only on evidence available to the authenticated user under backend access and consent rules.

The exact available actions depend on the account's role, hospital scope, visit assignment, record state, and configured backend features.

---

## Documents and AI assistance

MEDNEX includes document and AI-assisted record-review workflows. Depending on the configured environment, the pipeline may include:

1. Uploading a document and associating it with a patient.
2. Extracting text from supported documents using direct text extraction and/or OCR.
3. Splitting extracted text into chunks.
4. Creating embeddings and persisting searchable document representations.
5. Retrieving relevant passages for an authorized question.
6. Passing the retrieved evidence to the configured language model.
7. Presenting an answer that should be checked against the original record.

### Important processing distinction

A document status such as `processed` should not, by itself, be treated as proof that the PDF contains usable extracted text or that all chunks were successfully indexed and can be retrieved. When an AI response cannot answer a question about an uploaded report, investigate the whole path:

- Confirm that the original file exists in the configured storage location.
- Inspect the document record and its extracted text.
- Confirm that chunks and embeddings were created.
- Check vector-store connectivity and indexing logs.
- Confirm that retrieval returns passages from the intended document.
- Confirm that the prompt receives those passages and that the response distinguishes document evidence from other patient records.
- Verify patient, hospital, assignment, and consent restrictions before exposing retrieved content.

Re-indexing may help if indexing is incomplete, but it cannot fix missing source files, failed extraction, incorrect access scope, or a prompt that ignores retrieved evidence.

### AI safety

- AI-generated summaries are informational aids, not diagnoses or treatment instructions.
- Clinicians must verify clinical details against source records.
- Do not use AI output as the sole basis for clinical decisions.
- Never bypass authorization or patient-consent checks to make retrieval return more data.
- Do not send real patient data to external providers unless the deployment has been reviewed and explicitly configured for that use.

---

## Configuration reference

The following variables are present in `.env.example`. Actual behavior is determined by the backend settings and the active code path.

| Variable | Purpose |
|---|---|
| `APP_NAME` | Application display/name setting |
| `APP_ENV` | Environment name |
| `APP_DEBUG` | Development/debug behavior |
| `API_V1_PREFIX` | API route prefix |
| `LOG_LEVEL` | Logging level |
| `DATABASE_URL` | SQLAlchemy database connection URL |
| `POSTGRES_DB` | PostgreSQL database name for Docker Compose |
| `POSTGRES_USER` | PostgreSQL user for Docker Compose |
| `POSTGRES_PASSWORD` | PostgreSQL password for Docker Compose |
| `REDIS_URL` | Redis connection URL |
| `QDRANT_HOST` | Qdrant host |
| `QDRANT_PORT` | Qdrant HTTP port |
| `QDRANT_COLLECTION` | Qdrant collection name |
| `DEPENDENCY_CHECKS_ENABLED` | Controls configured dependency checks |
| `SECRET_KEY` | Secret used by authentication/security configuration |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime |
| `ALGORITHM` | JWT signing algorithm configuration |
| `GROQ_API_KEY` | Optional Groq provider credential |
| `GROQ_MODEL` | Groq model identifier |
| `INTAKE_USE_CLOUD_LLM` | Cloud-LLM option for visit intake, where supported |
| `STT_ENABLED` | Enables/disables configured speech-to-text support |
| `STT_MODEL` | Primary local speech-to-text model |
| `STT_DEVICE` | Speech-to-text execution device |
| `STT_COMPUTE_TYPE` | Speech-to-text compute configuration |
| `STT_FALLBACK_MODEL` | Fallback speech-to-text model |
| `CORS_ORIGINS` | Allowed browser origins |

Use `.env.example` as the starting point and inspect `backend/app/config/settings.py` for the active settings model. Do not assume a variable affects every AI feature; for example, a visit-intake option may not control the separate chat/retrieval path.

### Secrets

- Never commit `.env`.
- Never paste API keys into source files or public issue trackers.
- If a provider key has been exposed, revoke it and generate a replacement.
- Use different credentials for local development and shared environments.
- Do not reuse the example secret or database password in a deployed environment.

---

## Testing and build

### Backend tests

From the repository root, with the virtual environment active and dependencies installed:

```powershell
pytest
```

To run a specific test file:

```powershell
pytest backend\tests\test_file_name.py -q
```

Replace `test_file_name.py` with an actual test file in the checked-out repository. Review failures and warnings; do not treat a command that failed to start or only partially ran as a passing suite.

### Frontend production build

```powershell
cd frontend
npm run build
```

Vite writes the production bundle to `frontend/dist/`. A successful build verifies frontend compilation, not backend authorization, database integration, or browser-level behavior.

### Manual smoke-test checklist

Before sharing a development build, test at least:

- Login and logout for each role.
- Public patient registration.
- Super Admin hospital creation and Hospital Admin provisioning.
- Hospital Admin doctor management and visit creation for an existing patient.
- Doctor access to assigned visits and permitted documents.
- Patient access only to their own authorized records.
- Document upload, download, text extraction, indexing, and re-indexing.
- AI responses using evidence from the correct document.
- Denial of cross-hospital, unassigned, or non-consented access.
- Error states when the database, vector store, or model provider is unavailable.

---

## Troubleshooting

### Frontend cannot connect to the API

1. Confirm the backend is running.
2. Open `http://127.0.0.1:8001/health`.
3. Confirm the frontend API URL and port.
4. Check `CORS_ORIGINS` in `.env`.
5. Inspect the browser developer console and backend logs.

### Database connection fails

1. Run `docker compose ps`.
2. Inspect logs with `docker compose logs -f postgres`.
3. Confirm `DATABASE_URL` matches the database, username, password, and host port.
4. Check whether another process is using port `5434`.
5. Do not delete the database volume as a troubleshooting shortcut.

### Login or role access fails

- Verify that the selected workspace matches the account's actual backend role.
- Inspect the failed API request and backend logs.
- Use `/docs` to review the available API contracts.
- Do not attempt to grant access by editing frontend labels or browser storage.

### Patient ID or visit access is rejected

- Confirm that the patient ID exists and is entered correctly.
- Confirm that the requested action is allowed for the signed-in role.
- Check hospital scope, visit assignment, and patient permissions.
- Remember that a valid patient identifier is not a blanket authorization to access every record.

### AI cannot explain an uploaded document

- Confirm the file exists in the configured storage location.
- Inspect the document's extracted text rather than relying only on its status.
- Verify that indexing produced chunks and embeddings.
- Check Qdrant connectivity and retrieval results.
- Confirm the retrieved passages belong to the selected patient and intended document.
- Check backend logs for extraction, indexing, retrieval, and model-provider errors.
- Never solve retrieval failures by removing access or consent checks.

### Groq/model-provider request fails

- Confirm the provider credential is present in the backend environment.
- Confirm the configured model identifier is valid for the provider account.
- Check provider availability, rate limits, and backend logs.
- Do not expose the API key in frontend code or client-side network requests.

### Docker services do not start

- Check Docker Desktop is running.
- Run `docker compose ps` and inspect the logs for the failing service.
- Check local port conflicts.
- Keep the named volumes intact unless intentionally deleting stored data.

---

## Data persistence and backups

Docker Compose defines named volumes for:

- `postgres_data` — PostgreSQL database files.
- `redis_data` — Redis data.
- `qdrant_data` — Qdrant storage.

Uploaded documents use the backend's configured local storage location. Inspect the active settings and storage implementation to determine the exact path.

### Stop services without deleting stored data

```powershell
docker compose down
```

**Do not run `docker compose down -v` unless you intentionally want to delete the named volumes and their contents.** Do not delete the document storage directory as part of routine troubleshooting.

Back up the database, uploaded source files, and any required vector-store data as a coordinated process. Test restoration before relying on a backup. A database backup alone may not contain the uploaded PDF files.

---

## Security and privacy

This repository is a development codebase. Before any use beyond local testing:

- Set production-specific secrets and disable debug mode.
- Serve the application over HTTPS.
- Restrict CORS to trusted origins.
- Enforce authentication and authorization on every protected backend endpoint.
- Test role escalation, cross-hospital access, patient ownership, visit assignment, document downloads, and consent enforcement.
- Validate uploaded file types, sizes, paths, and content.
- Apply secure password handling, secret rotation, audit logging, and access monitoring.
- Establish backup, retention, deletion, and incident-response procedures.
- Avoid logging passwords, tokens, API keys, or unnecessary clinical content.
- Review third-party data processing before enabling external AI services.
- Perform security, privacy, clinical-safety, and applicable legal/compliance reviews before using real patient information.

**Do not use real patient information in an unreviewed development deployment.** Use synthetic records for development and demonstrations.

---

## Known limitations

- This is a development application; end-to-end validation is still required.
- The React frontend and legacy frontend may not provide identical workflows.
- The presence of a UI control does not prove the corresponding backend workflow is fully configured or tested.
- A document's processing status does not guarantee successful extraction, indexing, or retrieval.
- AI answers can be incomplete, inaccurate, or based on insufficient evidence.
- Dashboard counts and summaries may depend on available API data and pagination.
- The supplied local Docker configuration is not a production deployment architecture.
- No project license is specified in the current archive.

---

## Contributing

Contributions and issue reports should include:

1. A concise description of the problem or proposed change.
2. Steps to reproduce the issue.
3. Relevant backend logs or browser-console errors with secrets and patient-identifying information removed.
4. The affected role and workflow.
5. Tests added or run, including the actual result.

For changes involving access control, consent, or patient data, include tests that demonstrate both authorized access and denied access. Do not submit real patient records, `.env` files, credentials, database dumps, or private uploaded documents.

---

## License

No license file is included in this project archive. Until a license is added by the project owner, do not assume that public redistribution or reuse is permitted.
