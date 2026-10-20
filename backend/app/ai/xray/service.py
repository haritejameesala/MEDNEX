from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

import numpy as np
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, ImagingFinding, ImagingStudy

logger = logging.getLogger(__name__)


class ChestXrayAnalysisService:
    """Analyze chest X-ray images using TorchXRayVision."""

    def __init__(self) -> None:
        self._model: Any | None = None

    def _load_model(self):
        if self._model is None:
            import torchxrayvision as xrv

            logger.info("Loading TorchXRayVision DenseNet model...")

            self._model = xrv.models.DenseNet(
                weights="densenet121-res224-all"
            )
            self._model.eval()

            logger.info(
                "Loaded %d pathology classes.",
                len(self._model.pathologies),
            )

        return self._model

    def _load_image(self, image_path: str):
        import torchvision.transforms as transforms

        image = Image.open(image_path).convert("L")

        transform = transforms.Compose(
            [
                transforms.Resize((224, 224)),
                transforms.ToTensor(),
            ]
        )

        return transform(image)

    def _explain_finding(
        self,
        pathology: str,
        confidence: float,
    ) -> str:

        if confidence >= 0.8:
            return (
                f"The model strongly suggests {pathology}. "
                "Clinical review is recommended."
            )

        if confidence >= 0.5:
            return (
                f"The model indicates a possible {pathology}. "
                "Correlation with symptoms and radiologist review is recommended."
            )

        return (
            f"The model does not strongly indicate {pathology}."
        )

    def _build_finding(self, index: int, probability: float) -> dict[str, Any]:
        pathology = f"class_{index}"
        label = pathology.replace("_", " ")
        return {
            "finding_name": pathology,
            "label": label,
            "finding": label,
            "confidence": float(probability),
            "explanation": self._explain_finding(pathology, float(probability)),
            "disclaimer": (
                "This is AI-assisted analysis only and "
                "must not replace professional medical judgement."
            ),
        }

    def analyze_image(
        self,
        image_path: str,
    ) -> list[dict[str, Any]]:
        import torch

        model = self._load_model()

        image = self._load_image(image_path)

        image = image.unsqueeze(0)

        with torch.inference_mode():
            output = model(image)

        # Compatibility across TorchXRayVision versions
        if isinstance(output, dict):
            output = (
                output.get("logits")
                or output.get("preds")
                or output.get("output")
            )

        if isinstance(output, torch.Tensor):
            probs = output.squeeze().cpu().numpy()

        elif isinstance(output, np.ndarray):
            probs = output.squeeze()

        else:
            raise RuntimeError(
                f"Unexpected output type: {type(output)}"
            )

        labels = getattr(model, "pathologies", None)

        if labels is None:
            labels = [
                f"class_{i}"
                for i in range(len(probs))
            ]

        findings = []

        for pathology, confidence in zip(labels, probs):

            confidence = float(confidence)

            findings.append(
                {
                    "finding_name": pathology,
                    "label": pathology.replace("_", " "),
                    "finding": pathology.replace("_", " "),
                    "confidence": confidence,
                    "explanation": self._explain_finding(
                        pathology,
                        confidence,
                    ),
                    "disclaimer": (
                        "This is AI-assisted analysis only and "
                        "must not replace professional medical judgement."
                    ),
                }
            )

        findings.sort(
            key=lambda x: x["confidence"],
            reverse=True,
        )

        return findings

    async def analyze_and_store(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        patient_id: UUID,
        image_path: str,
        study_date: Any | None = None,
    ) -> dict[str, Any]:

        document = await db.get(Document, document_id)

        if document is None:
            raise ValueError("Document not found")

        findings = self.analyze_image(image_path)

        study = ImagingStudy(
            document_id=document_id,
            patient_id=patient_id,
            modality="xray",
            body_part="chest",
            findings="AI chest X-ray analysis completed",
            study_date=study_date or document.created_at.date(),
        )

        db.add(study)
        await db.flush()

        # Store only clinically meaningful findings
        for finding in findings:
            if finding["confidence"] < 0.50:
                continue

            db.add(
                ImagingFinding(
                    study_id=study.id,
                    finding_name=finding["finding_name"],
                    confidence=finding["confidence"],
                    location="chest",
                    model_used="torchxrayvision-densenet121",
                )
            )

        await db.commit()

        return {
            "study_id": str(study.id),
            "summary": "AI-assisted chest X-ray analysis completed.",
            "findings": findings[:5],
            "disclaimer": (
                "This is AI-assisted analysis only and "
                "must not replace professional medical judgement."
            ),
        }


xray_service = ChestXrayAnalysisService()