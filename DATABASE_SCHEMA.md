# HealthOS — AI-First Database Schema (MVP)

Design goal: the smallest schema that lets an AI model retrieve and reason over a
patient's medical history without repeatedly re-reading PDFs. 18 core tables,
PostgreSQL + Qdrant/pgvector, no hospital-ERP complexity. The four added since
the first draft (`medical_entities`, `ai_processing`, `embeddings`,
`imaging_findings`) exist to make the AI pipeline itself auditable, retryable,
and properly chunked — not to add hospital-management complexity.

---

## Part 1 — Core Tables (18)

| # | Table | Why it exists |
|---|-------|----------------|
| 1 | `users` | Login identity (patient, doctor, admin) |
| 2 | `patients` | The actual health profile — separate from `users` so one login can manage several profiles (self, kids, parents) |
| 3 | `hospitals` | Where care happened |
| 4 | `doctors` | Who provided care |
| 5 | `visits` | The event that ties a document/lab/med to a place and reason |
| 6 | `documents` | Every uploaded file + its overall AI processing state |
| 7 | `medical_entities` | Raw AI extraction audit trail — what the model pulled out, before it's split into typed tables |
| 8 | `ai_processing` | Per-stage log (OCR / extraction / embedding / summary) — retries and monitoring |
| 9 | `embeddings` | Chunk-level vector references for RAG (replaces a single `embedding_id`) |
| 10 | `lab_results` | Structured test values, extracted from lab report documents |
| 11 | `medications` | Structured prescription data |
| 12 | `medical_conditions` | Diagnoses, chronic conditions |
| 13 | `allergies` | Safety-critical, small, standalone |
| 14 | `imaging_studies` | X-ray/CT/MRI/ECG study metadata |
| 15 | `imaging_findings` | Individual AI findings per scan (replaces a single JSON blob) |
| 16 | `timeline_events` | Unified feed — one row per thing that happened |
| 17 | `ai_insights` | Generated summaries, risk flags, recommendations |
| 18 | `chat_history` | RAG conversation log (what was asked, what was retrieved) |

No `appointments`, `insurance`, `wearables`, or `family_relationships` tables in the
MVP — see Part 10 for why they're deferred.

---

## Part 2 — Table Definitions

### 1. `users`
Login/identity only — no medical data.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `email` | VARCHAR(255) | UNIQUE |
| `phone` | VARCHAR(20) | UNIQUE, nullable |
| `password_hash` | VARCHAR(255) | |
| `full_name` | VARCHAR(255) | |
| `role` | ENUM(`patient`,`doctor`,`hospital_admin`,`admin`) | default `patient` |
| `created_at`, `updated_at` | TIMESTAMPTZ | |

### 2. `patients`
The health profile. A `user` can own/manage multiple `patients` rows (self + family).

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `owner_user_id` | UUID | FK → `users.id` — the account managing this profile |
| `linked_user_id` | UUID | FK → `users.id`, nullable — set if this patient also has their own login (e.g. a spouse) |
| `full_name` | VARCHAR(255) | |
| `date_of_birth` | DATE | |
| `gender` | VARCHAR(20) | |
| `blood_group` | VARCHAR(5) | |
| `height_cm` | NUMERIC(5,2) | nullable |
| `weight_kg` | NUMERIC(5,2) | nullable |
| `created_at`, `updated_at` | TIMESTAMPTZ | |

Relationship: `users (1) → patients (many)`. This single column (`owner_user_id`)
is what gives you "family profiles" for free in the MVP.

### 3. `hospitals`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `name` | VARCHAR(255) | |
| `city` | VARCHAR(100) | |
| `address` | TEXT | nullable |
| `phone` | VARCHAR(20) | nullable |
| `created_at` | TIMESTAMPTZ | |

### 4. `doctors`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `hospital_id` | UUID | FK → `hospitals.id`, nullable (independent doctors allowed) |
| `name` | VARCHAR(255) | |
| `specialization` | VARCHAR(100) | nullable |
| `phone` | VARCHAR(20) | nullable |
| `created_at` | TIMESTAMPTZ | |

### 5. `visits`
The connective tissue — a visit is what a document, lab result, or medication is "about."

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `doctor_id` | UUID | FK → `doctors.id`, nullable |
| `hospital_id` | UUID | FK → `hospitals.id`, nullable |
| `visit_type` | ENUM(`consultation`,`lab_test`,`imaging`,`surgery`,`vaccination`,`emergency`,`follow_up`) | |
| `visit_date` | DATE | |
| `reason` | TEXT | nullable |
| `notes` | TEXT | nullable |
| `created_at` | TIMESTAMPTZ | |

### 6. `documents`
Every uploaded file. This is the raw intake point — everything else (lab_results,
medications, imaging_studies) is *derived* from a row here.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `visit_id` | UUID | FK → `visits.id`, nullable |
| `uploaded_by_user_id` | UUID | FK → `users.id` |
| `document_type` | ENUM(`prescription`,`lab_report`,`imaging`,`discharge_summary`,`bill`,`other`) | |
| `file_url` | TEXT | S3/R2 object path |
| `original_filename` | VARCHAR(255) | |
| `mime_type` | VARCHAR(100) | |
| `ocr_text` | TEXT | raw OCR output, nullable until processed |
| `ocr_engine` | ENUM(`qwen2.5-vl`,`paddleocr`) | which engine ran |
| `extracted_entities` | JSONB | raw structured-extraction output before it's split into lab_results/medications/etc |
| `ai_summary` | TEXT | plain-language explanation of this document |
| `processing_status` | ENUM(`uploaded`,`ocr_done`,`extracted`,`embedded`,`failed`) | quick-glance overall status; per-stage detail lives in `ai_processing` |
| `created_at`, `updated_at` | TIMESTAMPTZ | |

`embedding_id` has been removed — a document can produce many chunks, so vector
references now live in `embeddings` (table 9 below), one row per chunk.

### 7. `medical_entities`
Raw AI extraction, stored *before* it's split into `lab_results` / `medications` /
`medical_conditions`. This is the audit trail — if a downstream row looks wrong,
this is where you check what the model actually saw and how confident it was.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id` |
| `entity_type` | ENUM(`lab_value`,`medication`,`condition`,`allergy`,`imaging_finding`,`doctor`,`hospital`,`date`,`other`) | what kind of thing was extracted |
| `entity_name` | VARCHAR(255) | raw text as extracted, e.g. "Hb" |
| `entity_value` | VARCHAR(255) | raw value as extracted, e.g. "13.2 g/dL" |
| `normalized_name` | VARCHAR(255) | canonical form, e.g. "Hemoglobin" — nullable until a normalization pass runs |
| `confidence` | NUMERIC(4,3) | model confidence, 0.000–1.000 |
| `page_number` | INTEGER | nullable, for multi-page documents |
| `bounding_box` | JSONB | nullable — `{x, y, width, height}` on the source page image, for highlighting |
| `created_at` | TIMESTAMPTZ | |

Downstream tables (`lab_results`, `medications`, etc.) are written *from* rows
here by the application layer, but they don't FK back to `medical_entities` —
keeping that link is optional and can be added later via a `source_entity_id`
column if you want row-level traceability rather than just document-level.

### 8. `ai_processing`
One row per processing stage per document — replaces a single status field with
a full, retryable history.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id` |
| `processing_stage` | ENUM(`ocr`,`extraction`,`embedding`,`summary`) | |
| `model_used` | VARCHAR(100) | e.g. "qwen2.5-vl-7b" |
| `status` | ENUM(`pending`,`running`,`completed`,`failed`) | |
| `confidence` | NUMERIC(4,3) | nullable — overall confidence for this stage |
| `runtime_ms` | INTEGER | nullable — how long the stage took |
| `error_message` | TEXT | nullable — populated on failure, drives retry logic |
| `processed_at` | TIMESTAMPTZ | nullable until `status = completed`/`failed` |
| `created_at` | TIMESTAMPTZ | |

`documents.processing_status` stays as a cheap denormalized summary (for list
views); `ai_processing` is the source of truth for "what happened, and why did
it fail" — a failed stage can be retried by inserting a new row rather than
mutating history.

### 9. `embeddings`
Chunk-level, replacing the old single `documents.embedding_id`.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id` |
| `patient_id` | UUID | FK → `patients.id` (denormalized — lets you filter Qdrant-side queries without a join) |
| `chunk_number` | INTEGER | order of this chunk within the document |
| `chunk_text` | TEXT | the actual text that was embedded |
| `vector_id` | VARCHAR(255) | the Qdrant point ID this chunk maps to |
| `metadata` | JSONB | whatever's useful at query time, e.g. `{document_type, page_number}` |
| `created_at` | TIMESTAMPTZ | |

### 10. `lab_results`
One row per test value — not one row per report.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id` |
| `patient_id` | UUID | FK → `patients.id` (denormalized for fast queries) |
| `test_name` | VARCHAR(100) | e.g. "Hemoglobin" |
| `test_value` | NUMERIC(10,3) | |
| `unit` | VARCHAR(20) | e.g. "g/dL" |
| `reference_low` | NUMERIC(10,3) | nullable — lower bound of normal range |
| `reference_high` | NUMERIC(10,3) | nullable — upper bound of normal range |
| `status` | ENUM(`normal`,`high`,`low`) | computed at extraction time from value vs. range |
| `test_date` | DATE | |
| `created_at` | TIMESTAMPTZ | |

`reference_range` (free text) is replaced by `reference_low`/`reference_high` —
numeric bounds are what let the AI do trend analysis ("show every high
cholesterol reading") and plot ranges on a chart without re-parsing a string.
`is_abnormal` is replaced by `status`, which also tells you *which* direction.

### 11. `medications`
One row per prescribed medicine, not per prescription PDF.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id`, nullable |
| `patient_id` | UUID | FK → `patients.id` |
| `doctor_id` | UUID | FK → `doctors.id`, nullable |
| `medicine_name` | VARCHAR(255) | |
| `dosage` | VARCHAR(50) | e.g. "500mg" |
| `frequency` | VARCHAR(50) | e.g. "twice daily" |
| `duration` | VARCHAR(50) | e.g. "5 days" |
| `start_date`, `end_date` | DATE | nullable |
| `status` | ENUM(`active`,`completed`,`stopped`) | |
| `created_at` | TIMESTAMPTZ | |

### 12. `medical_conditions`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `visit_id` | UUID | FK → `visits.id`, nullable |
| `condition_name` | VARCHAR(255) | e.g. "Type 2 Diabetes" |
| `icd10_code` | VARCHAR(10) | nullable — e.g. "E11.9", filled opportunistically, not required at extraction time |
| `severity` | ENUM(`mild`,`moderate`,`severe`) | nullable |
| `confidence` | NUMERIC(4,3) | nullable — AI extraction confidence, 0.000–1.000 |
| `diagnosed_by` | UUID | FK → `doctors.id`, nullable |
| `diagnosis_date` | DATE | nullable |
| `status` | ENUM(`active`,`resolved`,`chronic`) | |
| `notes` | TEXT | nullable |
| `created_at` | TIMESTAMPTZ | |

`icd10_code` stays nullable by design — the AI extracts a diagnosis name first;
mapping to ICD-10 is a standardization step that can happen later (manually,
or via a lookup table) without blocking the MVP.

### 13. `allergies`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `allergen` | VARCHAR(255) | |
| `reaction` | VARCHAR(255) | nullable |
| `severity` | ENUM(`mild`,`moderate`,`severe`) | |
| `created_at` | TIMESTAMPTZ | |

### 14. `imaging_studies`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → `documents.id` |
| `patient_id` | UUID | FK → `patients.id` |
| `modality` | ENUM(`xray`,`ct`,`mri`,`ultrasound`,`ecg`,`dicom`) | |
| `body_part` | VARCHAR(100) | nullable |
| `findings` | TEXT | radiologist/report text, nullable |
| `study_date` | DATE | |
| `created_at` | TIMESTAMPTZ | |

The old `ai_findings` JSONB field is gone — a scan can have several distinct AI
findings (e.g. TorchXRayVision flags both "cardiomegaly" and "effusion" on one
chest X-ray), so each one is now its own row in `imaging_findings` instead of
being buried inside a JSON blob that's hard to query or aggregate.

### 15. `imaging_findings`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `study_id` | UUID | FK → `imaging_studies.id` |
| `finding_name` | VARCHAR(255) | e.g. "cardiomegaly" |
| `confidence` | NUMERIC(4,3) | model probability, 0.000–1.000 |
| `location` | VARCHAR(100) | nullable — e.g. "right lower lobe" |
| `model_used` | VARCHAR(100) | e.g. "torchxrayvision-densenet121" |
| `created_at` | TIMESTAMPTZ | |

This is what makes "show me every scan where the AI flagged cardiomegaly above
80% confidence" a plain SQL query instead of a JSON-scan.

### 16. `timeline_events`
One unified feed table. Everything else writes here so the frontend never has to
UNION five tables to render a timeline.

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `event_type` | ENUM(`consultation`,`lab_test`,`prescription`,`surgery`,`vaccination`,`imaging`,`diagnosis`,`ai_insight`) | |
| `source_table` | VARCHAR(50) | e.g. `"lab_results"` |
| `source_id` | UUID | id of the row in that table |
| `title` | VARCHAR(255) | e.g. "Hemoglobin test — 13.2 g/dL" |
| `description` | TEXT | nullable |
| `event_date` | DATE | |
| `created_at` | TIMESTAMPTZ | |

### 17. `ai_insights`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `insight_type` | ENUM(`health_summary`,`risk_analysis`,`medication_summary`,`follow_up_recommendation`,`trend_alert`) | |
| `content` | TEXT | |
| `source_document_ids` | JSONB | array of `documents.id` used to generate it |
| `model_used` | VARCHAR(100) | e.g. "qwen2.5-72b" |
| `created_at` | TIMESTAMPTZ | |

### 18. `chat_history`

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `patient_id` | UUID | FK → `patients.id` |
| `user_id` | UUID | FK → `users.id` |
| `role` | ENUM(`user`,`assistant`) | |
| `message` | TEXT | |
| `retrieved_context` | JSONB | document/lab/med IDs retrieved for this answer (RAG trace) |
| `created_at` | TIMESTAMPTZ | |

---

## Part 3 — ER Diagram

```mermaid
erDiagram
    USERS ||--o{ PATIENTS : owns
    PATIENTS ||--o{ VISITS : has
    HOSPITALS ||--o{ DOCTORS : employs
    HOSPITALS ||--o{ VISITS : hosts
    DOCTORS ||--o{ VISITS : conducts
    PATIENTS ||--o{ DOCUMENTS : uploads
    VISITS ||--o{ DOCUMENTS : generates
    DOCUMENTS ||--o{ MEDICAL_ENTITIES : extracts
    DOCUMENTS ||--o{ AI_PROCESSING : logs
    DOCUMENTS ||--o{ EMBEDDINGS : chunks
    DOCUMENTS ||--o{ LAB_RESULTS : yields
    DOCUMENTS ||--o{ MEDICATIONS : yields
    DOCUMENTS ||--o{ IMAGING_STUDIES : yields
    IMAGING_STUDIES ||--o{ IMAGING_FINDINGS : has
    PATIENTS ||--o{ LAB_RESULTS : has
    PATIENTS ||--o{ MEDICATIONS : takes
    PATIENTS ||--o{ MEDICAL_CONDITIONS : has
    PATIENTS ||--o{ ALLERGIES : has
    PATIENTS ||--o{ IMAGING_STUDIES : has
    PATIENTS ||--o{ EMBEDDINGS : owns
    PATIENTS ||--o{ TIMELINE_EVENTS : has
    PATIENTS ||--o{ AI_INSIGHTS : has
    PATIENTS ||--o{ CHAT_HISTORY : has
    DOCTORS ||--o{ MEDICATIONS : prescribes
    DOCTORS ||--o{ MEDICAL_CONDITIONS : diagnoses
    USERS ||--o{ CHAT_HISTORY : asks

    USERS {
        uuid id PK
        string email
        string role
    }
    PATIENTS {
        uuid id PK
        uuid owner_user_id FK
        string full_name
        date date_of_birth
    }
    HOSPITALS {
        uuid id PK
        string name
    }
    DOCTORS {
        uuid id PK
        uuid hospital_id FK
        string name
    }
    VISITS {
        uuid id PK
        uuid patient_id FK
        uuid doctor_id FK
        uuid hospital_id FK
        string visit_type
    }
    DOCUMENTS {
        uuid id PK
        uuid patient_id FK
        uuid visit_id FK
        string document_type
        string processing_status
    }
    MEDICAL_ENTITIES {
        uuid id PK
        uuid document_id FK
        string entity_type
        string entity_name
        numeric confidence
    }
    AI_PROCESSING {
        uuid id PK
        uuid document_id FK
        string processing_stage
        string status
        string error_message
    }
    EMBEDDINGS {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        int chunk_number
        string vector_id
    }
    LAB_RESULTS {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        string test_name
        numeric test_value
        numeric reference_low
        numeric reference_high
        string status
    }
    MEDICATIONS {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        uuid doctor_id FK
        string medicine_name
    }
    MEDICAL_CONDITIONS {
        uuid id PK
        uuid patient_id FK
        uuid diagnosed_by FK
        string condition_name
        string icd10_code
        string severity
    }
    ALLERGIES {
        uuid id PK
        uuid patient_id FK
        string allergen
    }
    IMAGING_STUDIES {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        string modality
    }
    IMAGING_FINDINGS {
        uuid id PK
        uuid study_id FK
        string finding_name
        numeric confidence
    }
    TIMELINE_EVENTS {
        uuid id PK
        uuid patient_id FK
        string event_type
        uuid source_id
    }
    AI_INSIGHTS {
        uuid id PK
        uuid patient_id FK
        string insight_type
    }
    CHAT_HISTORY {
        uuid id PK
        uuid patient_id FK
        uuid user_id FK
        string role
    }
```

---

## Part 4 — Document Processing Pipeline

```
Upload
  │
  ▼
documents row created (processing_status = "uploaded")
file saved to Cloudflare R2 / S3, file_url stored
  │
  ▼
OCR  (Qwen2.5-VL primary, PaddleOCR fallback)
  → ai_processing row: stage="ocr", status="running" → "completed"/"failed"
  → documents.ocr_text filled
  → documents.processing_status = "ocr_done"
  │
  ▼
Structured Extraction  (Qwen2.5-VL / Medical NER)
  → ai_processing row: stage="extraction"
  → raw output written to medical_entities (one row per extracted fact,
    with confidence, page_number, bounding_box — the audit trail)
  → application layer parses medical_entities and writes typed rows into
    lab_results / medications / medical_conditions / imaging_studies (+
    imaging_findings) as applicable
  → documents.processing_status = "extracted"
  │
  ▼
timeline_events row(s) created, one per extracted fact
  │
  ▼
Embeddings  (chunk ocr_text + ai_summary)
  → ai_processing row: stage="embedding"
  → text split into chunks; each chunk gets a row in embeddings
    (chunk_number, chunk_text, vector_id, metadata)
  → vectors written to Qdrant, collection keyed by patient_id
  → documents.processing_status = "embedded"
  │
  ▼
RAG  (Llama 3.2 / Qwen)
  query → embed query → Qdrant similarity search (filtered by patient_id)
        → retrieve matching chunks (via embeddings.vector_id) + linked
          structured rows
        → LLM composes answer, grounded in retrieved data
  │
  ▼
AI Answer  (also logged to chat_history.retrieved_context)
```

If any stage fails, its `ai_processing` row is marked `status = "failed"` with
`error_message` set — retrying means running that stage again and inserting a
new `ai_processing` row, not mutating the failed one, so you keep a full history
of what was retried and why.

The key idea: **`documents` is the landing zone, not the source of truth for
queries.** Once extraction finishes, the AI should almost never need to re-read
`ocr_text` — it queries `lab_results`, `medications`, `medical_conditions`, etc.
directly, and only falls back to the embedded document text for open-ended
questions the structured tables can't answer.

---

## Part 5 — Unified Timeline

Every meaningful write to the system also writes one row to `timeline_events`.
This keeps the timeline query trivial (`SELECT * FROM timeline_events WHERE
patient_id = ? ORDER BY event_date`) instead of unioning six tables at read time.

Trigger points:

| Source action | `event_type` | `title` example |
|---|---|---|
| New `visits` row | `consultation` / `surgery` / `vaccination` | "Consultation — Dr. Mehta, City Hospital" |
| New `lab_results` row | `lab_test` | "Hemoglobin — 13.2 g/dL" |
| New `medications` row | `prescription` | "Started Metformin 500mg" |
| New `imaging_studies` row | `imaging` | "Chest X-ray — Right lung" |
| New `medical_conditions` row | `diagnosis` | "Diagnosed: Type 2 Diabetes" |
| New `ai_insights` row (type = trend_alert) | `ai_insight` | "HbA1c trending up over 6 months" |

Implementation options, either works for MVP:
- **Application-level**: the FastAPI service writes both rows in the same
  transaction (simplest, easiest to debug).
- **DB-level**: PostgreSQL `AFTER INSERT` triggers on each source table that
  insert into `timeline_events` (keeps it consistent even if something bypasses
  the API).

Start with application-level; move to triggers only if you find writes coming
from more than one place.

---

## Part 6 — Document Storage Strategy

Already reflected in the `documents` table (Part 2, #6) — restating the intent:

| What | Where | Field |
|---|---|---|
| Original file (PDF/image/DICOM) | Object storage (S3/R2) | `documents.file_url` |
| OCR text | PostgreSQL | `documents.ocr_text` |
| Raw extracted entities (audit trail) | PostgreSQL | `medical_entities` rows |
| AI summary | PostgreSQL | `documents.ai_summary` |
| Chunk text + embedding pointers | PostgreSQL | `embeddings` rows (`chunk_text`, `vector_id`) |
| Actual vectors | Qdrant | keyed by `embeddings.vector_id`, filtered by `patient_id` |
| Overall processing status | PostgreSQL | `documents.processing_status` |
| Per-stage processing detail | PostgreSQL | `ai_processing` rows |

One row per file. Nothing about a document lives only in R2/S3 — Postgres always
has the searchable/queryable layer, storage just holds the bytes.

---

## Part 7 — Structured Medical Data

This is the core AI-first principle: **the AI reasons over rows, not PDFs.**

**Lab Report → `lab_results` rows**
```
"Blood_Report.pdf"  →  Hemoglobin: 13.2 g/dL  (row)
                        WBC: 7,200 /µL          (row)
                        Platelets: 250,000/µL   (row)
                        HbA1c: 6.1%             (row)
                        Cholesterol: 190 mg/dL  (row)
                        Creatinine: 0.9 mg/dL   (row)
```
Each becomes one `lab_results` row linked back to the source `documents.id`.
This is what makes "compare my HbA1c over the last 3 years" a simple SQL query
instead of an AI re-reading three PDFs.

**Prescription → `medications` rows**
```
"Prescription.jpg"  →  Metformin, 500mg, twice daily, 30 days, Dr. Mehta
```
One row per medicine, not one row per prescription image — a single prescription
photo can yield 3 `medications` rows.

---

## Part 8 — How the AI Models Touch the Database

```
Qwen2.5-VL (vision-language OCR + extraction)
   │
   ├─ reads the uploaded file directly (image/PDF page)
   ├─ outputs OCR text            → documents.ocr_text
   └─ outputs structured entities → medical_entities (raw, per-fact, with
                                     confidence + bounding_box — the audit layer)
        │
        ▼
   Application layer reads medical_entities and writes typed rows:
        → lab_results / medications / medical_conditions
        → imaging_studies + imaging_findings (one row per flagged finding)
        each ai_processing row for this document is updated with
        status/confidence/runtime as the stage completes
        │
        ▼
   Embedding step (any embedding model, e.g. bge-m3 or similar)
        → chunks ocr_text + ai_summary
        → one embeddings row per chunk (chunk_number, chunk_text, vector_id)
        → writes vectors to Qdrant, metadata = {patient_id, document_id, document_type}
        │
        ▼
   Llama 3.2 / Qwen (RAG + explanation + chat)
        │
        ├─ Structured questions ("What's my current HbA1c?")
        │     → query lab_results/medications directly (no vector search needed)
        │
        └─ Open-ended questions ("Explain my discharge summary")
              → Qdrant similarity search filtered by patient_id
              → retrieve relevant chunks + linked structured rows
              → LLM composes grounded answer
              → logged to chat_history
```

Practical rule of thumb: **if the question can be answered by a SQL query on
structured tables, skip the vector search entirely** — it's faster and more
accurate. Reserve RAG/embeddings for free-text questions about document content
that doesn't fit the structured schema (discharge summary narratives, doctor's
free-text notes, etc.).

---

## Part 9 — Where Each Type of Data Lives

| Data | Store | Why |
|---|---|---|
| Users, patients, visits, doctors, hospitals | **PostgreSQL** | Relational, transactional, needs joins/constraints |
| Lab results, medications, conditions, allergies, imaging metadata/findings | **PostgreSQL** | Structured, queryable, needs exact filtering ("HbA1c > 6.5", "cardiomegaly > 0.8 confidence") |
| Raw extraction audit trail (`medical_entities`) | **PostgreSQL** | Needs to join back to `documents`; small enough per document, and you'll query it by document/entity type, not by similarity |
| Per-stage processing log (`ai_processing`) | **PostgreSQL** | Operational data — needs filtering by status/stage for retry queues and monitoring dashboards |
| Timeline events | **PostgreSQL** | Needs ordering, filtering, pagination |
| AI insights, chat history | **PostgreSQL** | Structured logs, needs to join back to patient |
| Original files (PDFs, images, DICOM) | **Object storage (S3/R2)** | Large binary blobs; Postgres shouldn't hold file bytes |
| OCR text, AI summaries, chunk text | **PostgreSQL** | Text but still structured/queryable, and small enough (`embeddings.chunk_text` keeps the exact text next to its vector pointer) |
| Embedding vectors | **Qdrant** | Needs similarity search (ANN), which Postgres/pgvector does far less efficiently at scale than a dedicated vector DB — `embeddings.vector_id` is the only thing that ties the two stores together |

Rule: **if you'd ever run a `WHERE` clause with an exact value on it → Postgres.
If you'd ever run "find things similar to this" → Qdrant. If it's raw file bytes
→ object storage.**

---

## Part 10 — Deferred Tables (Post-MVP)

Not included now — add only once the core loop (upload → extract → timeline →
chat) is working end-to-end.

| Future table | Purpose | Why deferred |
|---|---|---|
| `appointments` | Upcoming/past scheduled visits, reminders | Overlaps with `visits`; only needed once scheduling/notifications are built |
| `family_relationships` | Explicit relationship type (parent/child/spouse) between patients under one account | `patients.owner_user_id` already covers "who manages this profile" for MVP; relationship *type* is cosmetic until the UI needs to label it |
| `insurance_policies` | Policy numbers, coverage, claims | Entirely separate domain (billing/insurance), no AI dependency yet |
| `wearable_data` | Heart rate, steps, sleep, SpO2 time series from devices | High-volume time-series data — better suited to a dedicated time-series store (e.g. TimescaleDB) than the core schema |
| `ai_recommendations` | Hospital/doctor recommendations, preventive-care nudges | Can initially just be an `insight_type` inside `ai_insights`; split out only if recommendation logic grows complex enough to need its own state machine (accepted/dismissed/acted-on) |

Adding any of these later requires no changes to the 18 core tables — they all
just FK onto `patients.id`, which is the stable anchor of the whole schema.

---

## Summary

- **18 core tables**, all anchored to `patients.id`.
- **`documents` is the intake point**; `lab_results` / `medications` /
  `medical_conditions` / `imaging_studies` (+ `imaging_findings`) are where the
  AI actually reads from.
- **`medical_entities` is the raw extraction audit trail** — every fact the
  model pulled out, with confidence and location, before it's split into typed
  tables. Debug extraction quality here, not by re-reading PDFs.
- **`ai_processing` replaces a single status field with a full, retryable
  history** — one row per pipeline stage per document, so failures can be
  retried and performance can be monitored per stage/model.
- **`embeddings` is chunk-level, not document-level** — a long discharge
  summary can have 10 chunks, each independently retrievable, instead of one
  opaque `embedding_id`.
- **`timeline_events` is a write-through feed table**, not a computed view — keeps
  timeline reads O(1) query complexity.
- **Postgres holds structure, Qdrant holds meaning, object storage holds bytes.**
- Family, insurance, wearables, and appointments are one FK away when you need
  them — nothing in this schema needs to be redesigned to add them.