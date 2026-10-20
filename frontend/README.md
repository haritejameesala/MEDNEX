# MEDNEX React frontend

The primary frontend is now React + Vite. The existing static HTML/CSS/JS client is preserved under `web/` as a fallback while advanced clinical workflows are migrated.

## Run on Windows PowerShell

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The API defaults to `http://localhost:8001`; if your FastAPI backend uses port 8000, open `http://localhost:3000/?api=http://localhost:8000`.

## Included React workflows

- Login workspace dropdown validates against the actual `/api/v1/auth/me` role; it does not grant a role.
- Role-specific navigation for Super Admin, Hospital Admin, Doctor, and Patient.
- Visible account / hospital / doctor / patient identifier.
- Hospital visit CRM with existing-patient selection, visit modal, doctor assignment, status filtering, and period metrics.
- Hospital and doctor directories, document upload linked to a patient and optional visit, document download, patient record lookup, patient permission controls, and Activity view.
- Compact responsive layout with loading states, error feedback, keyboard focus styling, and semantic form labels.

## Compatibility and scope

The FastAPI backend and its endpoint contracts are unchanged. `legacy.html` and `web/` are retained for existing AI assistant, advanced EMR, and prescription workflows not yet ported to React. The React app should be tested against the local database before being treated as production-ready. Backend authorization remains authoritative; frontend visibility is not a security boundary.
