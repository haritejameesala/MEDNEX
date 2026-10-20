from app.api.v1.activity.router import router as activity_router
"""API version package for the MEDNEX backend."""

from app.api.v1.auth.router import router as auth_router
from app.api.v1.consent.router import router as consent_router
from app.api.v1.doctors.router import router as doctors_router
from app.api.v1.documents.router import router as documents_router
from app.api.v1.hospitals.router import router as hospitals_router
from app.api.v1.chat.router import router as chat_router
from app.api.v1.patients.router import router as patients_router
from app.api.v1.prescriptions.router import router as prescriptions_router
from app.api.v1.summary.router import router as summary_router
from app.api.v1.timeline.router import router as timeline_router
from app.api.v1.visits.router import router as visits_router
from app.api.v1.xray.router import router as xray_router
from app.api.v1.rag.router import router as rag_router
from app.api.v1.reports.router import router as reports_router
from app.api.v1.drug_interactions.router import router as drug_interactions_router
from app.api.v1.stt.router import router as stt_router

__all__ = [
    "auth_router",
    "activity_router",
    "consent_router",
    "doctors_router",
    "documents_router",
    "hospitals_router",
    "patients_router",
    "prescriptions_router",
    "chat_router",
    "summary_router",
    "timeline_router",
    "visits_router",
    "xray_router",
    "rag_router",
    "reports_router",
    "drug_interactions_router",
    "stt_router",
]
