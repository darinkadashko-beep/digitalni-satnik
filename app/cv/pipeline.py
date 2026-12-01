from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from app.cv.classifier import get_classifier, get_device, is_ready, warmup
from app.cv.image_processor import process_garment_image
from app.schemas import CVAnalysisResult


def warmup_cv_model() -> None:
    """Eagerly load Fashion-CLIP weights and precompute text prompt embeddings."""
    warmup()


def get_cv_status() -> Dict[str, Any]:
    """Return health/status metadata for the CV model."""
    clf = get_classifier()
    return {
        "model_name": clf.get_model_name(),
        "device": get_device(),
        "ready": is_ready(),
    }


def analyze_garment_image(
    image_path: str | Path,
    output_dir: str | Path,
    item_uid: str | None = None,
) -> CVAnalysisResult:
    """
    End-to-end Computer Vision pipeline for a garment photo:
      1. Segments and crops garment into studio cutout (_cutout.png) and 4:5 card (_card.png),
         plus EXIF-oriented original (_orig<ext>).
      2. Extracts dominant garment color strictly from foreground garment pixels.
      3. Classifies garment using Fashion-CLIP (patrickjohncyh/fashion-clip) on CUDA/CPU.
      4. Returns validated CVAnalysisResult Pydantic model.
    """
    processed = process_garment_image(
        image_path=image_path,
        output_dir=output_dir,
        item_uid=item_uid,
    )

    clf = get_classifier()
    classification = clf.classify(
        clip_image=processed.clip_image,
        color_name=processed.color.color_name,
        color_family=processed.color.color_family,
    )

    return CVAnalysisResult(
        suggested_name=classification.suggested_name,
        category=classification.category,
        subcategory=classification.subcategory,
        season=classification.season,
        warmth_level=classification.warmth_level,
        style=classification.style,
        color_name=processed.color.color_name,
        color_hex=processed.color.color_hex,
        color_family=processed.color.color_family,
        weather_tags=classification.weather_tags,
        confidence=classification.confidence,
        top_predictions=classification.top_predictions,
        original_filename=processed.original_filename,
        processed_filename=processed.processed_filename,
        thumb_filename=processed.thumb_filename,
        model_used=classification.model_used,
    )
