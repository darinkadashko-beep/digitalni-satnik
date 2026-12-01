from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import Garment, SavedOutfit
from app.schemas import (
    OutfitRecommendRequest,
    OutfitRecommendResponse,
    SavedOutfitCreate,
    SavedOutfitRead,
)
from app.services.outfit_engine import recommend_outfits
from app.services.weather import CityNotFoundError, InvalidPresetError, get_weather

router = APIRouter(prefix="/api/outfits", tags=["outfits"])


@router.post("/recommend", response_model=OutfitRecommendResponse)
async def recommend_outfits_endpoint(
    payload: OutfitRecommendRequest,
    db: Session = Depends(get_db),
) -> OutfitRecommendResponse:
    try:
        weather = await get_weather(
            city=payload.city,
            lat=payload.lat,
            lon=payload.lon,
            preset=payload.preset,
            day_offset=payload.day_offset,
        )
    except CityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidPresetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    garments_db = list(db.scalars(select(Garment).order_by(Garment.id.asc())).all())
    garments = [g.to_read_schema() for g in garments_db]

    return recommend_outfits(
        garments=garments,
        weather=weather,
        occasion=payload.occasion,
        locked_garment_ids=payload.locked_garment_ids,
        exclude_garment_ids=payload.exclude_garment_ids,
        count=payload.count,
        seed=payload.seed,
    )


@router.get("/saved", response_model=list[SavedOutfitRead])
def list_saved_outfits(db: Session = Depends(get_db)) -> list[SavedOutfitRead]:
    saved_rows = list(
        db.scalars(
            select(SavedOutfit).order_by(SavedOutfit.created_at.desc(), SavedOutfit.id.desc())
        ).all()
    )
    if not saved_rows:
        return []

    all_ids: set[int] = set()
    for row in saved_rows:
        if isinstance(row.garment_ids_json, list):
            for gid in row.garment_ids_json:
                try:
                    all_ids.add(int(gid))
                except (TypeError, ValueError):
                    continue

    garments_by_id: dict[int, Garment] = {}
    if all_ids:
        garments = list(db.scalars(select(Garment).where(Garment.id.in_(all_ids))).all())
        garments_by_id = {g.id: g for g in garments}

    return [row.to_read_schema(garments_by_id) for row in saved_rows]


@router.post("/saved", response_model=SavedOutfitRead)
def create_saved_outfit(
    payload: SavedOutfitCreate,
    db: Session = Depends(get_db),
) -> SavedOutfitRead:
    unique_ids = list(dict.fromkeys(payload.garment_ids))
    garments = list(db.scalars(select(Garment).where(Garment.id.in_(unique_ids))).all())
    garments_by_id = {g.id: g for g in garments}

    found_ids = [gid for gid in unique_ids if gid in garments_by_id]
    if not found_ids:
        raise HTTPException(
            status_code=404,
            detail="Žádný z vybraných kusů oblečení nebyl v šatníku nalezen.",
        )

    saved = SavedOutfit(
        title=payload.title.strip(),
        occasion=payload.occasion,
        garment_ids_json=found_ids,
        weather_summary=payload.weather_summary.strip(),
        temperature_c=payload.temperature_c,
        reasoning=payload.reasoning.strip(),
        notes=payload.notes.strip(),
    )
    db.add(saved)

    for gid in found_ids:
        garments_by_id[gid].times_worn = int(garments_by_id[gid].times_worn or 0) + 1

    db.commit()
    db.refresh(saved)
    return saved.to_read_schema(garments_by_id)


@router.delete("/saved/{outfit_id}")
def delete_saved_outfit(
    outfit_id: int,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    saved = db.get(SavedOutfit, outfit_id)
    if saved is None:
        raise HTTPException(
            status_code=404,
            detail=f"Uložený outfit s ID {outfit_id} nebyl v Lookbooku nalezen.",
        )

    db.delete(saved)
    db.commit()
    return {"deleted": True, "id": outfit_id}
