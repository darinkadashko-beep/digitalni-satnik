from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.outfits import router as outfits_router
from app.api.wardrobe import ALLOWED_IMAGE_EXTENSIONS, import_demo_photos, router as wardrobe_router
from app.api.weather import router as weather_router
from app.config import (
    APP_DIR,
    AUTO_SEED_DEMO,
    CATEGORY_LABELS_CS,
    COLOR_FAMILY_LABELS_CS,
    CV_MODEL_NAME,
    DEFAULT_CITY,
    OCCASION_LABELS_CS,
    SAMPLE_PHOTOS_DIR,
    SEASON_LABELS_CS,
    STYLE_LABELS_CS,
    UPLOADS_DIR,
)
from app.db.database import SessionLocal, get_db, init_db
from app.db.models import Garment
from app.schemas import HealthResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("digitalni_satnik")

STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _should_auto_seed() -> bool:
    env_override = os.getenv("AUTO_SEED_DEMO")
    if env_override is not None:
        return env_override.strip() != "0"
    return bool(AUTO_SEED_DEMO)


def _read_cv_status() -> dict[str, Any]:
    try:
        from app.cv.pipeline import get_cv_status

        raw = get_cv_status()
        if isinstance(raw, dict):
            return {
                "cv_model": str(raw.get("model_name") or raw.get("cv_model") or CV_MODEL_NAME),
                "cv_device": str(raw.get("device") or raw.get("cv_device") or "cpu"),
                "cv_ready": bool(raw.get("ready") if "ready" in raw else raw.get("cv_ready", False)),
            }
    except Exception as exc:  # noqa: BLE001
        logger.debug("CV status není k dispozici: %s", exc)

    return {
        "cv_model": CV_MODEL_NAME,
        "cv_device": "unknown",
        "cv_ready": False,
    }


def _try_warmup_cv() -> None:
    try:
        from app.cv.pipeline import warmup_cv_model

        warmup_cv_model()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Warmup CV modelu přeskočen: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Databáze inicializována.")

    if _should_auto_seed():
        db = SessionLocal()
        try:
            count = int(db.scalar(select(func.count(Garment.id))) or 0)
            has_samples = (
                SAMPLE_PHOTOS_DIR.exists()
                and any(
                    p.is_file() and p.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS
                    for p in SAMPLE_PHOTOS_DIR.iterdir()
                )
            )
            if count == 0 and has_samples:
                logger.info(
                    "Šatník je prázdný — spouštím automatický import vzorových fotek z %s...",
                    SAMPLE_PHOTOS_DIR,
                )
                _try_warmup_cv()
                result = import_demo_photos(db, force=False)
                logger.info(
                    "Automatický import dokončen: %d kusů přidáno, %d přeskočeno, %d chyb (%d ms).",
                    len(result.items),
                    result.skipped,
                    len(result.errors),
                    result.processing_ms,
                )
            else:
                logger.info("Šatník již obsahuje %d kusů — auto-seed přeskočen.", count)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Automatický import vzorového šatníku selhal: %s", exc)
        finally:
            db.close()

    yield


app = FastAPI(
    title="Digitální šatník",
    description="Chytrý digitální šatník s AI kategorizací (Fashion-CLIP), Open-Meteo počasím a návrhem outfitů.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

app.include_router(wardrobe_router)
app.include_router(weather_router)
app.include_router(outfits_router)


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    wardrobe_count = int(db.scalar(select(func.count(Garment.id))) or 0)
    cv_info = _read_cv_status()
    return HealthResponse(
        status="ok",
        wardrobe_count=wardrobe_count,
        cv_model=cv_info["cv_model"],
        cv_device=cv_info["cv_device"],
        cv_ready=cv_info["cv_ready"],
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index_page(request: Request) -> HTMLResponse:
    index_file = Path(TEMPLATES_DIR) / "index.html"
    if not index_file.is_file():
        return HTMLResponse(
            content=(
                "<!doctype html><html lang='cs'><head><meta charset='utf-8'>"
                "<title>Digitální šatník</title></head>"
                "<body style='font-family:system-ui,sans-serif;padding:2rem;'>"
                "<h1>Digitální šatník — API běží</h1>"
                "<p>Šablona <code>app/templates/index.html</code> zatím nebyla vytvořena. "
                "Dokumentace API je dostupná na <a href='/docs'>/docs</a>.</p>"
                "</body></html>"
            ),
            status_code=200,
        )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "category_labels": CATEGORY_LABELS_CS,
            "season_labels": SEASON_LABELS_CS,
            "style_labels": STYLE_LABELS_CS,
            "occasion_labels": OCCASION_LABELS_CS,
            "color_family_labels": COLOR_FAMILY_LABELS_CS,
            "default_city": DEFAULT_CITY,
        },
    )
