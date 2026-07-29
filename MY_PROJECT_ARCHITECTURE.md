# HealthOS Architecture

## Design Philosophy

HealthOS is an **AI-powered Personal Health Operating System** focused on solving fragmented medical records.

The architecture is intentionally simple so that a single developer can build a functional MVP within one week.

The primary focus is on **Artificial Intelligence**, while keeping the backend modular and maintainable.

Every component should directly support the AI workflow.

Avoid unnecessary complexity and over-engineering.

---

# Technology Stack

## Frontend

- Streamlit

## Backend

- FastAPI

## Database

- PostgreSQL

## Vector Database

- Qdrant

## File Storage

- Local Storage (`uploads/`)

---

# AI Stack

## OCR & Document Understanding

- Qwen2.5-VL (Primary)
- PaddleOCR (Fallback)

## Medical Entity Extraction

- Qwen2.5-VL

## Embeddings

- BAAI BGE-M3

## Retrieval-Augmented Generation

- Qwen 3 / Llama 3.2
- Qdrant

## Chest X-ray Analysis

- TorchXRayVision

---

# Project Structure

```
HealthOS/

backend/
│
├── app/
│   │
│   ├── main.py
│   │
│   ├── core/
│   │
│   ├── config/
│   │
│   ├── database/
│   │
│   ├── models/
│   │
│   ├── schemas/
│   │
│   ├── api/
│   │
│   ├── services/
│   │
│   ├── ai/
│   │   ├── ocr/
│   │   ├── extraction/
│   │   ├── embeddings/
│   │   ├── rag/
│   │   ├── summary/
│   │   ├── xray/
│   │   └── drug_interaction/
│   │
│   ├── storage/
│   │
│   └── utils/
│
├── uploads/
│
└── requirements.txt


frontend/
│
├── app.py
│
├── pages/
│
├── components/
│
└── services/
```

---

# Layer Architecture

```
Streamlit UI
      │
      ▼
FastAPI API
      │
      ▼
Service Layer
      │
      ├──────────────┐
      │              │
      ▼              ▼
Database         AI Modules
      │              │
      └──────┬───────┘
             ▼
         API Response
```

### Rules

- APIs should never directly call AI models.
- APIs should never contain business logic.
- Services coordinate database operations and AI.
- AI modules should never access API routes.
- Database models should not contain business logic.

---

# AI Workflow

```
Medical Document Upload
            │
            ▼
OCR
(Qwen2.5-VL / PaddleOCR)
            │
            ▼
Medical Entity Extraction
            │
            ▼
Store Structured Data
            │
            ├──────────────┐
            │              │
            ▼              ▼
Medical Timeline   Drug Interaction Check
            │
            ▼
Generate Embeddings
            │
            ▼
Qdrant
            │
            ▼
AI Health Chat (RAG)
            │
      ┌─────┴─────┐
      ▼           ▼
Clinical      Report
Summary      Explanation
```

---

# X-ray Analysis Workflow

```
Upload Chest X-ray
        │
        ▼
TorchXRayVision
        │
        ▼
Detect Findings
        │
        ▼
Store Results
        │
        ▼
Generate AI Explanation
```

---

# Folder Responsibilities

## api/

- FastAPI routes
- Request validation
- Response formatting

No business logic.

---

## services/

Business logic.

Coordinates

- Database
- AI Modules
- File Storage

---

## models/

SQLAlchemy database models.

---

## schemas/

Pydantic request and response models.

---

## ai/

Contains all AI modules.

### ocr/

OCR pipeline.

### extraction/

Medical entity extraction.

### embeddings/

Embedding generation.

### rag/

Medical chat.

### summary/

Clinical summaries and report explanation.

### xray/

Chest X-ray analysis.

### drug_interaction/

Drug interaction detection.

---

## storage/

File upload and retrieval.

---

## utils/

Shared helper functions.

---

# Coding Rules

- One responsibility per file.
- Keep functions small and modular.
- Avoid duplicate code.
- Use dependency injection.
- Use async FastAPI where appropriate.
- Add proper logging.
- Handle exceptions gracefully.
- Never mix AI logic with API logic.
- Keep AI prompts in separate files.
- Follow consistent naming conventions.

---

# Development Order

## Phase 1

Backend Foundation

- FastAPI
- PostgreSQL
- Authentication
- Patient Profile
- Hospital
- Doctor
- Visits
- Document Upload

↓

## Phase 2

OCR & Medical Entity Extraction

- OCR
- Document Understanding
- Structured Medical Records

↓

## Phase 3

Medical Timeline

- Timeline Generation
- Timeline APIs

↓

## Phase 4

AI Health Chat (RAG)

- Embeddings
- Qdrant
- Medical Chat
- Citations

↓

## Phase 5

AI Insights

- Clinical Summary
- Report Explanation
- Drug Interaction Detection

↓

## Phase 6

Chest X-ray Analysis

- X-ray Upload
- AI Detection
- AI Explanation

---

# MVP Features

- User Authentication
- Patient Profile
- Hospital & Doctor Management
- Medical Document Upload
- OCR & Document Understanding
- Medical Entity Extraction
- Structured Health Records
- Medical Timeline
- AI Health Chat (RAG)
- Clinical Summary
- Report Explanation
- Drug Interaction Detection
- Chest X-ray Analysis

---

# Future Scope

- Hospital Recommendation
- Doctor Recommendation
- Insurance Integration
- Wearable Device Integration
- AI Health Risk Prediction
- Clinical Trial Recommendation
- Voice Assistant
- AI Care Coordinator

---

# Architecture Principles

- AI-first design.
- Patient-centric data ownership.
- Modular and scalable.
- Simple MVP implementation.
- No unnecessary abstractions.
- Every feature should contribute directly to the AI workflow.
- No new architecture should be introduced after this document is finalized.