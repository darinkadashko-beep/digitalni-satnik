from __future__ import annotations

import hashlib
import io
import logging
import tempfile
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import (
    CATEGORY_LABELS_CS,
    COLOR_FAMILY_LABELS_CS,
    SAMPLE_PHOTOS_DIR,
    SEASON_LABELS_CS,
    STYLE_LABELS_CS,
    UPLOADS_DIR,
)
from app.db.database import get_db
from app.db.models import Garment
from app.schemas import (
    CVAnalysisResult,
    CategoryKey,
    ColorFamilyKey,
    GarmentRead,
    GarmentUpdate,
    SeasonKey,
    StyleKey,
    UploadBatchResponse,
    UploadErrorItem,
    WardrobeListResponse,
    WardrobeStats,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wardrobe", tags=["wardrobe"])

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_ZIP_BYTES = 120 * 1024 * 1024  # 120 MB
MAX_ZIP_IMAGES = 50


def _normalize_search(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower().strip())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_cv_analysis(image_path: Path, output_dir: Path, item_uid: str) -> CVAnalysisResult:
    """Thin wrapper around the computer-vision pipeline (easy to mock in unit tests)."""
    from app.cv.pipeline import analyze_garment_image

    return analyze_garment_image(image_path, output_dir, item_uid=item_uid)


def _validate_image_bytes(filename: str, raw_bytes: bytes) -> Optional[str]:
    """Validate extension, size, and image readability. Returns Czech error message or None."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return (
            f"Nepodporovaný formát souboru ({ext or 'bez přípony'}). "
            "Povolené formáty jsou JPG, JPEG, PNG a WEBP."
        )
    if not raw_bytes:
        return "Soubor je prázdný."
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        return "Soubor je příliš velký (maximální povolená velikost je 20 MB)."

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        return "Soubor není platný nebo je poškozený obrázek."

    return None


def _safe_delete_upload_files(
    db: Session,
    filenames: list[str],
    uploads_dir: Optional[Path] = None,
) -> None:
    """Delete files from uploads_dir only if no remaining Garment references them."""
    target_uploads = uploads_dir or UPLOADS_DIR
    unique_names = {name.strip() for name in filenames if name and name.strip()}
    if not unique_names:
        return

    for fname in unique_names:
        still_used = db.scalar(
            select(func.count(Garment.id)).where(
                (Garment.original_filename == fname)
                | (Garment.processed_filename == fname)
                | (Garment.thumb_filename == fname)
            )
        )
        if still_used and still_used > 0:
            continue
        target = target_uploads / Path(fname).name
        try:
            if target.is_file():
                target.unlink()
        except OSError as exc:
            logger.warning("Nepodařilo se smazat soubor %s: %s", target, exc)


def _deduplicate_garment_name(
    db: Session,
    raw_name: str,
    exclude_id: Optional[int] = None,
) -> str:
    """Ensure every garment has a distinct name; append ' (2)', ' (3)' if already taken."""
    base = (raw_name or "").strip()[:120] or "Oblečení"
    stmt = select(Garment.id, Garment.name)
    rows = db.execute(stmt).all()
    existing_lower = {
        (name or "").strip().lower()
        for gid, name in rows
        if name and (exclude_id is None or gid != exclude_id)
    }

    if base.lower() not in existing_lower:
        return base

    idx = 2
    while True:
        suffix = f" ({idx})"
        candidate = f"{base[: 120 - len(suffix)].rstrip()}{suffix}"
        if candidate.lower() not in existing_lower:
            return candidate
        idx += 1


def _process_and_store_garment(
    db: Session,
    source_filename: str,
    raw_bytes: bytes,
    uploads_dir: Optional[Path] = None,
) -> Garment:
    """Run CV pipeline on validated image bytes and persist the resulting Garment."""
    target_uploads = uploads_dir or UPLOADS_DIR
    target_uploads.mkdir(parents=True, exist_ok=True)
    file_hash = _sha256_bytes(raw_bytes)
    ext = Path(source_filename).suffix.lower() or ".jpg"
    item_uid = uuid.uuid4().hex[:12]

    with tempfile.TemporaryDirectory(prefix="satnik_cv_") as tmp_dir:
        tmp_input = Path(tmp_dir) / f"{item_uid}{ext}"
        tmp_input.write_bytes(raw_bytes)
        analysis = run_cv_analysis(tmp_input, target_uploads, item_uid=item_uid)

    raw_name = analysis.suggested_name.strip()[:120] or analysis.subcategory
    unique_name = _deduplicate_garment_name(db, raw_name)

    garment = Garment(
        file_hash=file_hash,
        name=unique_name,
        category=analysis.category,
        subcategory=analysis.subcategory.strip()[:80] or "Oblečení",
        season=analysis.season,
        warmth_level=max(1, min(5, int(analysis.warmth_level))),
        style=analysis.style,
        color_name=analysis.color_name.strip()[:64] or "Neutrální",
        color_hex=analysis.color_hex.strip()[:16] or "#888888",
        color_family=analysis.color_family,
        weather_tags=list(analysis.weather_tags or []),
        source_filename=Path(source_filename).name[:255],
        original_filename=analysis.original_filename,
        processed_filename=analysis.processed_filename,
        thumb_filename=analysis.thumb_filename,
        ai_confidence=float(analysis.confidence),
        ai_top_predictions=[pred.model_dump() for pred in analysis.top_predictions],
        ai_model=analysis.model_used,
    )
    db.add(garment)
    db.commit()
    db.refresh(garment)
    return garment


def _compute_stats(all_garments: list[Garment]) -> WardrobeStats:
    by_category: dict[str, int] = {}
    by_season: dict[str, int] = {}
    in_laundry = 0
    favorites = 0

    for g in all_garments:
        by_category[g.category] = by_category.get(g.category, 0) + 1
        by_season[g.season] = by_season.get(g.season, 0) + 1
        if g.in_laundry:
            in_laundry += 1
        if g.is_favorite:
            favorites += 1

    total = len(all_garments)
    return WardrobeStats(
        total=total,
        available=total - in_laundry,
        in_laundry=in_laundry,
        favorites=favorites,
        by_category=by_category,
        by_season=by_season,
    )


def _matches_search(g: Garment, norm_q: str) -> bool:
    haystack_parts = [
        g.name,
        g.subcategory,
        g.color_name,
        g.category,
        CATEGORY_LABELS_CS.get(g.category, ""),
        g.season,
        SEASON_LABELS_CS.get(g.season, ""),
        g.style,
        STYLE_LABELS_CS.get(g.style, ""),
        g.color_family,
        COLOR_FAMILY_LABELS_CS.get(g.color_family, ""),
        g.notes or "",
        g.source_filename or "",
        " ".join(g.weather_tags or []),
    ]
    haystack = _normalize_search(" ".join(haystack_parts))
    return all(token in haystack for token in norm_q.split())


def import_demo_photos(
    db: Session,
    force: bool = False,
    sample_dir: Optional[Path] = None,
    uploads_dir: Optional[Path] = None,
) -> UploadBatchResponse:
    """Import sample garment images from sample_photos/ into DB via CV pipeline."""
    target_sample_dir = sample_dir or SAMPLE_PHOTOS_DIR
    target_uploads_dir = uploads_dir or UPLOADS_DIR
    started = time.perf_counter()
    imported: list[GarmentRead] = []
    errors: list[UploadErrorItem] = []
    skipped = 0

    if not target_sample_dir.exists() or not target_sample_dir.is_dir():
        return UploadBatchResponse(
            items=[],
            skipped=0,
            errors=[
                UploadErrorItem(
                    filename=str(target_sample_dir),
                    error="Složka se vzorovými fotkami nebyla nalezena.",
                )
            ],
            processing_ms=0,
        )

    existing_hashes: set[str] = set()
    existing_sources: set[str] = set()
    if not force:
        rows = db.execute(select(Garment.file_hash, Garment.source_filename)).all()
        existing_hashes = {r[0] for r in rows if r[0]}
        existing_sources = {r[1] for r in rows if r[1]}

    photo_paths = sorted(
        p for p in target_sample_dir.iterdir()
        if p.is_file() and p.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS
    )

    for photo_path in photo_paths:
        try:
            raw_bytes = photo_path.read_bytes()
        except OSError as exc:
            errors.append(
                UploadErrorItem(
                    filename=photo_path.name,
                    error=f"Nepodařilo se načíst soubor: {exc}",
                )
            )
            continue

        file_hash = _sha256_bytes(raw_bytes)
        if not force and (file_hash in existing_hashes or photo_path.name in existing_sources):
            skipped += 1
            continue

        val_error = _validate_image_bytes(photo_path.name, raw_bytes)
        if val_error:
            errors.append(UploadErrorItem(filename=photo_path.name, error=val_error))
            continue

        try:
            garment = _process_and_store_garment(
                db,
                photo_path.name,
                raw_bytes,
                uploads_dir=target_uploads_dir,
            )
            imported.append(garment.to_read_schema())
            existing_hashes.add(file_hash)
            existing_sources.add(photo_path.name)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.exception("Chyba při importu vzorové fotky %s", photo_path.name)
            errors.append(
                UploadErrorItem(
                    filename=photo_path.name,
                    error=f"Zpracování obrázku selhalo: {exc}",
                )
            )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return UploadBatchResponse(
        items=imported,
        skipped=skipped,
        errors=errors,
        processing_ms=elapsed_ms,
    )


@router.get("", response_model=WardrobeListResponse)
def list_wardrobe(
    category: Optional[CategoryKey] = None,
    season: Optional[SeasonKey] = None,
    style: Optional[StyleKey] = None,
    color_family: Optional[ColorFamilyKey] = None,
    q: Optional[str] = None,
    include_laundry: bool = True,
    favorite_only: bool = False,
    db: Session = Depends(get_db),
) -> WardrobeListResponse:
    all_garments = list(
        db.scalars(
            select(Garment).order_by(Garment.is_favorite.desc(), Garment.created_at.desc(), Garment.id.desc())
        ).all()
    )
    stats = _compute_stats(all_garments)

    filtered = all_garments
    if category is not None:
        filtered = [g for g in filtered if g.category == category]
    if season is not None:
        filtered = [g for g in filtered if g.season == season]
    if style is not None:
        filtered = [g for g in filtered if g.style == style]
    if color_family is not None:
        filtered = [g for g in filtered if g.color_family == color_family]
    if not include_laundry:
        filtered = [g for g in filtered if not g.in_laundry]
    if favorite_only:
        filtered = [g for g in filtered if g.is_favorite]
    if q and q.strip():
        norm_q = _normalize_search(q)
        filtered = [g for g in filtered if _matches_search(g, norm_q)]

    return WardrobeListResponse(
        items=[g.to_read_schema() for g in filtered],
        total=len(filtered),
        stats=stats,
    )


@router.get("/{garment_id}", response_model=GarmentRead)
def get_garment(garment_id: int, db: Session = Depends(get_db)) -> GarmentRead:
    garment = db.get(Garment, garment_id)
    if garment is None:
        raise HTTPException(
            status_code=404,
            detail=f"Kousek s ID {garment_id} nebyl v šatníku nalezen.",
        )
    return garment.to_read_schema()


@router.post("/upload", response_model=UploadBatchResponse)
def upload_garments(
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> UploadBatchResponse:
    if not files:
        raise HTTPException(status_code=400, detail="Nebyl vybrán žádný soubor k nahrání.")

    started = time.perf_counter()
    items: list[GarmentRead] = []
    errors: list[UploadErrorItem] = []

    for upload in files:
        filename = Path(upload.filename or "neznamy_soubor").name
        try:
            raw_bytes = upload.file.read()
        except Exception as exc:  # noqa: BLE001
            errors.append(UploadErrorItem(filename=filename, error=f"Soubor se nepodařilo přečíst: {exc}"))
            continue
        finally:
            try:
                upload.file.close()
            except Exception:  # noqa: BLE001
                pass

        val_error = _validate_image_bytes(filename, raw_bytes)
        if val_error:
            errors.append(UploadErrorItem(filename=filename, error=val_error))
            continue

        try:
            garment = _process_and_store_garment(db, filename, raw_bytes)
            items.append(garment.to_read_schema())
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.exception("Chyba při nahrávání obrázku %s", filename)
            errors.append(
                UploadErrorItem(
                    filename=filename,
                    error=f"Analýza obrázku selhala: {exc}",
                )
            )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return UploadBatchResponse(
        items=items,
        skipped=0,
        errors=errors,
        processing_ms=elapsed_ms,
    )


@router.post("/upload-zip", response_model=UploadBatchResponse)
def upload_garments_zip(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> UploadBatchResponse:
    started = time.perf_counter()
    filename = Path(file.filename or "archiv.zip").name

    try:
        zip_bytes = file.file.read()
    finally:
        try:
            file.file.close()
        except Exception:  # noqa: BLE001
            pass

    if not zip_bytes:
        raise HTTPException(status_code=400, detail="Nahraný ZIP archiv je prázdný.")
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise HTTPException(
            status_code=400,
            detail="ZIP archiv je příliš velký (maximální velikost je 120 MB).",
        )
    if Path(filename).suffix.lower() != ".zip" and not zipfile.is_zipfile(io.BytesIO(zip_bytes)):
        raise HTTPException(
            status_code=400,
            detail="Nahraný soubor není platný ZIP archiv (.zip).",
        )

    items: list[GarmentRead] = []
    errors: list[UploadErrorItem] = []
    skipped = 0

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            entries = sorted(zf.infolist(), key=lambda info: info.filename)
            processed_images = 0

            for info in entries:
                if info.is_dir():
                    continue
                member_path = Path(info.filename)
                parts = member_path.parts
                # Ignore __MACOSX metadata, hidden files, and unsafe traversal paths
                if any(part == "__MACOSX" or part == ".." or part.startswith(".") for part in parts):
                    continue
                basename = member_path.name
                if not basename or basename.startswith("._"):
                    continue

                ext = member_path.suffix.lower()
                if ext not in ALLOWED_IMAGE_EXTENSIONS:
                    # Non-image helper files in ZIP are quietly ignored
                    continue

                if processed_images >= MAX_ZIP_IMAGES:
                    errors.append(
                        UploadErrorItem(
                            filename=filename,
                            error=f"Archiv obsahuje více než {MAX_ZIP_IMAGES} obrázků — zpracováno bylo prvních {MAX_ZIP_IMAGES}.",
                        )
                    )
                    break

                if info.file_size > MAX_IMAGE_BYTES:
                    errors.append(
                        UploadErrorItem(
                            filename=basename,
                            error="Obrázek v archivu přesahuje limit 20 MB a byl přeskočen.",
                        )
                    )
                    continue

                processed_images += 1
                try:
                    raw_bytes = zf.read(info)
                except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                    errors.append(
                        UploadErrorItem(
                            filename=basename,
                            error=f"Nepodařilo se rozbalit soubor z archivu: {exc}",
                        )
                    )
                    continue

                val_error = _validate_image_bytes(basename, raw_bytes)
                if val_error:
                    errors.append(UploadErrorItem(filename=basename, error=val_error))
                    continue

                try:
                    garment = _process_and_store_garment(db, basename, raw_bytes)
                    items.append(garment.to_read_schema())
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    logger.exception("Chyba při zpracování obrázku %s ze ZIP archivu", basename)
                    errors.append(
                        UploadErrorItem(
                            filename=basename,
                            error=f"Analýza obrázku selhala: {exc}",
                        )
                    )
    except zipfile.BadZipFile:
        raise HTTPException(
            status_code=400,
            detail="Nahraný soubor je poškozený nebo není platný ZIP archiv.",
        )

    if not items and not errors:
        errors.append(
            UploadErrorItem(
                filename=filename,
                error="V ZIP archivu nebyly nalezeny žádné podporované obrázky (JPG, PNG, WEBP).",
            )
        )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return UploadBatchResponse(
        items=items,
        skipped=skipped,
        errors=errors,
        processing_ms=elapsed_ms,
    )


@router.post("/import-demo", response_model=UploadBatchResponse)
def import_demo_endpoint(
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> UploadBatchResponse:
    return import_demo_photos(db, force=force)


@router.patch("/{garment_id}", response_model=GarmentRead)
def update_garment(
    garment_id: int,
    payload: GarmentUpdate,
    db: Session = Depends(get_db),
) -> GarmentRead:
    garment = db.get(Garment, garment_id)
    if garment is None:
        raise HTTPException(
            status_code=404,
            detail=f"Kousek s ID {garment_id} nebyl v šatníku nalezen.",
        )

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is not None:
            setattr(garment, field, value)

    db.commit()
    db.refresh(garment)
    return garment.to_read_schema()


@router.post("/{garment_id}/reanalyze", response_model=GarmentRead)
def reanalyze_garment(
    garment_id: int,
    db: Session = Depends(get_db),
) -> GarmentRead:
    garment = db.get(Garment, garment_id)
    if garment is None:
        raise HTTPException(
            status_code=404,
            detail=f"Kousek s ID {garment_id} nebyl v šatníku nalezen.",
        )

    candidate_paths: list[Path] = []
    if garment.original_filename:
        candidate_paths.append(UPLOADS_DIR / Path(garment.original_filename).name)
    if garment.processed_filename:
        candidate_paths.append(UPLOADS_DIR / Path(garment.processed_filename).name)
    if garment.source_filename:
        candidate_paths.append(SAMPLE_PHOTOS_DIR / Path(garment.source_filename).name)

    source_path = next((p for p in candidate_paths if p.is_file()), None)
    if source_path is None:
        raise HTTPException(
            status_code=404,
            detail="Zdrojový obrázek pro opětovnou analýzu nebyl na disku nalezen.",
        )

    old_files = [
        garment.original_filename,
        garment.processed_filename,
        garment.thumb_filename,
    ]
    new_uid = uuid.uuid4().hex[:12]

    try:
        with tempfile.TemporaryDirectory(prefix="satnik_reanalyze_") as tmp_dir:
            ext = source_path.suffix.lower() or ".jpg"
            tmp_copy = Path(tmp_dir) / f"{new_uid}{ext}"
            tmp_copy.write_bytes(source_path.read_bytes())
            analysis = run_cv_analysis(tmp_copy, UPLOADS_DIR, item_uid=new_uid)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Opětovná analýza selhala pro kousek %s", garment_id)
        raise HTTPException(
            status_code=500,
            detail=f"Opětovná AI analýza selhala: {exc}",
        ) from exc

    raw_name = analysis.suggested_name.strip()[:120] or analysis.subcategory
    garment.name = _deduplicate_garment_name(db, raw_name, exclude_id=garment.id)
    garment.category = analysis.category
    garment.subcategory = analysis.subcategory.strip()[:80] or "Oblečení"
    garment.season = analysis.season
    garment.warmth_level = max(1, min(5, int(analysis.warmth_level)))
    garment.style = analysis.style
    garment.color_name = analysis.color_name.strip()[:64] or "Neutrální"
    garment.color_hex = analysis.color_hex.strip()[:16] or "#888888"
    garment.color_family = analysis.color_family
    garment.weather_tags = list(analysis.weather_tags or [])
    garment.original_filename = analysis.original_filename
    garment.processed_filename = analysis.processed_filename
    garment.thumb_filename = analysis.thumb_filename
    garment.ai_confidence = float(analysis.confidence)
    garment.ai_top_predictions = [pred.model_dump() for pred in analysis.top_predictions]
    garment.ai_model = analysis.model_used

    db.commit()
    db.refresh(garment)

    new_files = {garment.original_filename, garment.processed_filename, garment.thumb_filename}
    obsolete = [f for f in old_files if f and f not in new_files]
    _safe_delete_upload_files(db, obsolete)

    return garment.to_read_schema()


@router.delete("/{garment_id}")
def delete_garment(
    garment_id: int,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    garment = db.get(Garment, garment_id)
    if garment is None:
        raise HTTPException(
            status_code=404,
            detail=f"Kousek s ID {garment_id} nebyl v šatníku nalezen.",
        )

    files_to_remove = [
        garment.original_filename,
        garment.processed_filename,
        garment.thumb_filename,
    ]
    db.delete(garment)
    db.commit()
    _safe_delete_upload_files(db, files_to_remove)

    return {"deleted": True, "id": garment_id}
