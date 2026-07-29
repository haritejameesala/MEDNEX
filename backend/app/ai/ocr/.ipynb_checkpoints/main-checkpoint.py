from pathlib import Path
from typing import Dict, List, Union

from paddleocr import PaddleOCR


class PaddleOCRService:
    """
    PaddleOCR wrapper for HealthOS.
    """

    def __init__(self):
        self.ocr = PaddleOCR(
            lang="en",
        )

    def extract_text(self, image_path: Union[str, Path]) -> Dict:
        """
        Extract text from an image.

        Returns:
            {
                "full_text": "...",
                "blocks": [...]
            }
        """

        result = self.ocr.predict(str(image_path))

        blocks = []
        full_text = []

        for page in result:
            if page["rec_texts"] is None:
                continue

            texts = page["rec_texts"]
            scores = page["rec_scores"]
            boxes = page["rec_boxes"]

            for text, score, box in zip(texts, scores, boxes):

                blocks.append(
                    {
                        "text": text,
                        "confidence": float(score),
                        "bounding_box": box.tolist()
                        if hasattr(box, "tolist")
                        else box,
                    }
                )

                full_text.append(text)

        return {
            "full_text": "\n".join(full_text),
            "blocks": blocks,
        }

ocr = PaddleOCRService()

result = ocr.extract_text("image.png")

print(result["full_text"])