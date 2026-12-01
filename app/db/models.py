from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.config import CV_MODEL_NAME
from app.db.database import Base
from app.schemas import GarmentRead, PredictionCandidate, SavedOutfitRead

VALID_CATEGORIES = {"top", "bottom", "outerwear", "dress", "shoes", "accessory"}
VALID_SEASONS = {"summer", "spring_autumn", "winter", "all_season"}
VALID_STYLES = {"casual", "streetwear", "smart_casual", "sport", "evening"}
VALID_COLOR_FAMILIES = {"neutral", "blue", "green", "red", "warm", "purple"}
VALID_OCCASIONS = {"everyday", "work", "streetwear", "sport", "evening"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _upload_url(filename: str) -> str:
    clean = (filename or "").strip().lstrip("/")
    return f"/uploads/{clean}" if clean else ""


class Garment(Base):
    __tablename__ = "garments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_hash: Mapped[str] = mapped_column(String(64), index=True, default="")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="top")
    subcategory: Mapped[str] = mapped_column(String(80), nullable=False, default="Tričko")
    season: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="all_season")
    warmth_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    style: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="casual")
    color_name: Mapped[str] = mapped_column(String(64), nullable=False, default="Neutrální")
    color_hex: Mapped[str] = mapped_column(String(16), nullable=False, default="#888888")
    color_family: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="neutral")
    weather_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    source_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    processed_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    thumb_filename: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    ai_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ai_top_predictions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    ai_model: Mapped[str] = mapped_column(String(120), nullable=False, default=CV_MODEL_NAME)

    in_laundry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    times_worn: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    def to_read_schema(self) -> GarmentRead:
        category = self.category if self.category in VALID_CATEGORIES else "top"
        season = self.season if self.season in VALID_SEASONS else "all_season"
        style = self.style if self.style in VALID_STYLES else "casual"
        color_family = self.color_family if self.color_family in VALID_COLOR_FAMILIES else "neutral"
        warmth = max(1, min(5, int(self.warmth_level or 3)))

        raw_tags = self.weather_tags if isinstance(self.weather_tags, list) else []
        weather_tags = [str(tag) for tag in raw_tags if tag]

        predictions: list[PredictionCandidate] = []
        raw_preds = self.ai_top_predictions if isinstance(self.ai_top_predictions, list) else []
        for pred in raw_preds:
            if not isinstance(pred, dict):
                continue
            pred_cat = pred.get("category", category)
            if pred_cat not in VALID_CATEGORIES:
                pred_cat = category
            try:
                score = max(0.0, min(1.0, float(pred.get("score", 0.0))))
                label = str(pred.get("label", "")).strip()
                if label:
                    predictions.append(
                        PredictionCandidate(
                            label=label,
                            category=pred_cat,  # type: ignore[arg-type]
                            score=score,
                        )
                    )
            except (TypeError, ValueError):
                continue

        created = self.created_at or _utcnow()
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)

        orig = self.original_filename or self.processed_filename or self.thumb_filename
        cutout = self.processed_filename or orig
        thumb = self.thumb_filename or cutout

        return GarmentRead(
            id=self.id,
            name=self.name or self.subcategory or "Oblečení",
            category=category,  # type: ignore[arg-type]
            subcategory=self.subcategory or "Oblečení",
            season=season,  # type: ignore[arg-type]
            warmth_level=warmth,
            style=style,  # type: ignore[arg-type]
            color_name=self.color_name or "Neutrální",
            color_hex=self.color_hex or "#888888",
            color_family=color_family,  # type: ignore[arg-type]
            weather_tags=weather_tags,
            in_laundry=bool(self.in_laundry),
            is_favorite=bool(self.is_favorite),
            notes=self.notes or "",
            image_url=_upload_url(orig),
            cutout_url=_upload_url(cutout),
            thumb_url=_upload_url(thumb),
            source_filename=self.source_filename or "",
            ai_confidence=max(0.0, min(1.0, float(self.ai_confidence or 0.0))),
            ai_top_predictions=predictions,
            ai_model=self.ai_model or CV_MODEL_NAME,
            times_worn=int(self.times_worn or 0),
            created_at=created,
        )


class SavedOutfit(Base):
    __tablename__ = "saved_outfits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    occasion: Mapped[str] = mapped_column(String(32), nullable=False, default="everyday")
    garment_ids_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    weather_summary: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    temperature_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
    )

    def to_read_schema(self, garments_by_id: dict[int, Garment]) -> SavedOutfitRead:
        occasion = self.occasion if self.occasion in VALID_OCCASIONS else "everyday"
        ids = self.garment_ids_json if isinstance(self.garment_ids_json, list) else []
        items: list[GarmentRead] = []
        for gid in ids:
            try:
                garment = garments_by_id.get(int(gid))
            except (TypeError, ValueError):
                garment = None
            if garment is not None:
                items.append(garment.to_read_schema())

        created = self.created_at or _utcnow()
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)

        return SavedOutfitRead(
            id=self.id,
            title=self.title,
            occasion=occasion,  # type: ignore[arg-type]
            items=items,
            weather_summary=self.weather_summary or "",
            temperature_c=self.temperature_c,
            reasoning=self.reasoning or "",
            notes=self.notes or "",
            created_at=created,
        )
