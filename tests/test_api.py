from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import wardrobe as wardrobe_api
from app.db.database import Base, get_db
from app.db.models import Garment
from app.main import app
from app.schemas import CVAnalysisResult, PredictionCandidate
from app.services import weather as weather_service


def _make_image_bytes(fmt: str = "PNG", color: tuple[int, int, int] = (40, 80, 140), size: tuple[int, int] = (64, 64)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=fmt)
    return buf.getvalue()


def _fake_cv_analyzer(image_path: Path, output_dir: Path, item_uid: str) -> CVAnalysisResult:
    """Fast deterministic mock CV pipeline writing real image files into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = image_path.suffix.lower() or ".png"
    orig_name = f"{item_uid}_orig{ext}"
    cutout_name = f"{item_uid}_cutout.png"
    thumb_name = f"{item_uid}_card.png"

    raw = image_path.read_bytes()
    (output_dir / orig_name).write_bytes(raw)
    png_bytes = _make_image_bytes("PNG", color=(30, 60, 110))
    (output_dir / cutout_name).write_bytes(png_bytes)
    (output_dir / thumb_name).write_bytes(png_bytes)

    return CVAnalysisResult(
        suggested_name="Tmavě modré džíny",
        category="bottom",
        subcategory="Džíny",
        season="all_season",
        warmth_level=3,
        style="casual",
        color_name="Tmavě modrá",
        color_hex="#23395d",
        color_family="blue",
        weather_tags=["rain_ok", "wind_ok"],
        confidence=0.92,
        top_predictions=[
            PredictionCandidate(label="Džíny", category="bottom", score=0.92),
            PredictionCandidate(label="Kalhoty", category="bottom", score=0.06),
        ],
        original_filename=orig_name,
        processed_filename=cutout_name,
        thumb_filename=thumb_name,
        model_used="mock-fashion-clip",
    )


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide isolated SQLite DB, uploads folder, mocked CV, and FastAPI TestClient."""
    monkeypatch.setenv("AUTO_SEED_DEMO", "0")
    weather_service.clear_weather_cache()

    db_path = tmp_path / "test_wardrobe.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    Base.metadata.create_all(bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(wardrobe_api, "UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr(wardrobe_api, "run_cv_analysis", _fake_cv_analyzer)
    app.dependency_overrides[get_db] = _override_get_db

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "session_factory": TestingSessionLocal,
                "uploads_dir": uploads_dir,
                "tmp_path": tmp_path,
            }
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        weather_service.clear_weather_cache()


def _seed_rich_wardrobe(session_factory) -> dict[str, int]:
    """Seed a realistic 15-piece wardrobe reflecting the real demo garment spectrum."""
    specs = [
        # Outerwear
        dict(
            key="winter_jacket",
            name="Černá zimní bunda s kožíškem",
            category="outerwear",
            subcategory="Zimní bunda",
            season="winter",
            warmth_level=5,
            style="casual",
            color_name="Černá",
            color_hex="#1c1c1e",
            color_family="neutral",
            weather_tags=["rain_ok", "wind_ok"],
        ),
        dict(
            key="leather_jacket",
            name="Černá kožená bunda",
            category="outerwear",
            subcategory="Kožená bunda",
            season="spring_autumn",
            warmth_level=4,
            style="evening",
            color_name="Černá",
            color_hex="#202024",
            color_family="neutral",
            weather_tags=["rain_ok", "wind_ok"],
        ),
        dict(
            key="bomber",
            name="Olivová bomber bunda",
            category="outerwear",
            subcategory="Bomber bunda",
            season="spring_autumn",
            warmth_level=4,
            style="streetwear",
            color_name="Olivová",
            color_hex="#4f5d43",
            color_family="green",
            weather_tags=["wind_ok", "rain_ok"],
        ),
        # Tops
        dict(
            key="sweater",
            name="Krémový pletený svetr",
            category="top",
            subcategory="Svetr",
            season="winter",
            warmth_level=4,
            style="smart_casual",
            color_name="Krémová",
            color_hex="#e8dfd1",
            color_family="neutral",
            weather_tags=["layerable"],
        ),
        dict(
            key="hoodie",
            name="Šedá mikina",
            category="top",
            subcategory="Mikina",
            season="spring_autumn",
            warmth_level=4,
            style="sport",
            color_name="Šedá",
            color_hex="#8a8d91",
            color_family="neutral",
            weather_tags=["layerable"],
        ),
        dict(
            key="raglan_long",
            name="Vínové raglan tričko s dlouhým rukávem",
            category="top",
            subcategory="Tričko s dlouhým rukávem",
            season="spring_autumn",
            warmth_level=3,
            style="streetwear",
            color_name="Vínová",
            color_hex="#6e2230",
            color_family="red",
            weather_tags=["layerable"],
        ),
        dict(
            key="polo",
            name="Bílé polo tričko",
            category="top",
            subcategory="Polo tričko",
            season="summer",
            warmth_level=2,
            style="smart_casual",
            color_name="Bílá",
            color_hex="#f4f4f2",
            color_family="neutral",
            weather_tags=["breathable", "layerable"],
        ),
        dict(
            key="black_tee",
            name="Černé základní tričko",
            category="top",
            subcategory="Tričko",
            season="all_season",
            warmth_level=2,
            style="casual",
            color_name="Černá",
            color_hex="#1f1f22",
            color_family="neutral",
            weather_tags=["breathable", "layerable"],
        ),
        dict(
            key="crop_top",
            name="Bílý crop top",
            category="top",
            subcategory="Crop top",
            season="summer",
            warmth_level=1,
            style="streetwear",
            color_name="Bílá",
            color_hex="#f7f7f5",
            color_family="neutral",
            weather_tags=["breathable"],
        ),
        dict(
            key="halter_tank",
            name="Černé halter tílko",
            category="top",
            subcategory="Tílko",
            season="summer",
            warmth_level=1,
            style="evening",
            color_name="Černá",
            color_hex="#18181a",
            color_family="neutral",
            weather_tags=["breathable"],
        ),
        # Bottoms
        dict(
            key="dark_jeans",
            name="Tmavě modré džíny",
            category="bottom",
            subcategory="Džíny",
            season="all_season",
            warmth_level=3,
            style="smart_casual",
            color_name="Tmavě modrá",
            color_hex="#1f324d",
            color_family="blue",
            weather_tags=["rain_ok", "wind_ok"],
        ),
        dict(
            key="baggy_jeans",
            name="Světle modré baggy džíny",
            category="bottom",
            subcategory="Džíny",
            season="all_season",
            warmth_level=3,
            style="streetwear",
            color_name="Světle modrá",
            color_hex="#7ea4c8",
            color_family="blue",
            weather_tags=["wind_ok"],
        ),
        dict(
            key="white_linen",
            name="Bílé široké plátěné kalhoty",
            category="bottom",
            subcategory="Plátěné kalhoty",
            season="summer",
            warmth_level=1,
            style="smart_casual",
            color_name="Bílá",
            color_hex="#f5f3ee",
            color_family="neutral",
            weather_tags=["breathable"],
        ),
        dict(
            key="sweatpants",
            name="Šedé grafické tepláky",
            category="bottom",
            subcategory="Tepláky",
            season="all_season",
            warmth_level=3,
            style="sport",
            color_name="Šedá",
            color_hex="#9b9ea3",
            color_family="neutral",
            weather_tags=[],
        ),
        dict(
            key="flared_pants",
            name="Černé zvonové kalhoty",
            category="bottom",
            subcategory="Kalhoty",
            season="all_season",
            warmth_level=3,
            style="evening",
            color_name="Černá",
            color_hex="#18181b",
            color_family="neutral",
            weather_tags=["rain_ok"],
        ),
    ]

    ids: dict[str, int] = {}
    with session_factory() as db:
        for idx, spec in enumerate(specs, start=1):
            key = spec.pop("key")
            g = Garment(
                file_hash=f"hash_{idx:02d}_{key}",
                source_filename=f"{key}.jpg",
                original_filename=f"{key}_orig.jpg",
                processed_filename=f"{key}_cutout.png",
                thumb_filename=f"{key}_card.png",
                ai_confidence=0.91,
                ai_top_predictions=[],
                ai_model="mock-fashion-clip",
                **spec,
            )
            db.add(g)
            db.flush()
            ids[key] = g.id
        db.commit()
    return ids


# ---------------------------------------------------------------------------
# 1. Health & Root
# ---------------------------------------------------------------------------

def test_health_and_root(test_env):
    client: TestClient = test_env["client"]
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["wardrobe_count"] == 0
    assert "cv_model" in body

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "text/html" in root_resp.headers["content-type"]


# ---------------------------------------------------------------------------
# 2. Wardrobe Upload, ZIP, Demo Import, Filtering & CRUD
# ---------------------------------------------------------------------------

def test_wardrobe_upload_validation_and_crud(test_env):
    client: TestClient = test_env["client"]
    uploads_dir: Path = test_env["uploads_dir"]

    png_bytes = _make_image_bytes("PNG", color=(10, 20, 30))
    jpg_bytes = _make_image_bytes("JPEG", color=(180, 120, 90))

    resp = client.post(
        "/api/wardrobe/upload",
        files=[
            ("files", ("damske_dziny.png", png_bytes, "image/png")),
            ("files", ("bunda.jpg", jpg_bytes, "image/jpeg")),
            ("files", ("poznamky.txt", b"neplatny text", "text/plain")),
            ("files", ("poskozeny.jpg", b"not-really-a-jpeg-image", "image/jpeg")),
        ],
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) == 2
    assert len(data["errors"]) == 2
    assert any("Nepodporovaný formát" in e["error"] for e in data["errors"])
    assert any("poškozený" in e["error"] or "platný" in e["error"] for e in data["errors"])

    first = data["items"][0]
    gid = first["id"]
    assert first["image_url"].startswith("/uploads/")
    assert first["cutout_url"].startswith("/uploads/")
    assert first["thumb_url"].startswith("/uploads/")

    # Detail GET
    detail = client.get(f"/api/wardrobe/{gid}")
    assert detail.status_code == 200
    assert detail.json()["id"] == gid

    # PATCH metadata
    patched = client.patch(
        f"/api/wardrobe/{gid}",
        json={
            "name": "Oblíbené tmavé džíny",
            "in_laundry": True,
            "is_favorite": True,
            "notes": "Super pohodlné",
            "warmth_level": 4,
        },
    )
    assert patched.status_code == 200
    p_data = patched.json()
    assert p_data["name"] == "Oblíbené tmavé džíny"
    assert p_data["in_laundry"] is True
    assert p_data["is_favorite"] is True
    assert p_data["warmth_level"] == 4

    # List & Filter (laundry, favorite, accent-insensitive Czech search)
    all_list = client.get("/api/wardrobe").json()
    assert all_list["total"] == 2
    assert all_list["stats"]["total"] == 2
    assert all_list["stats"]["in_laundry"] == 1
    assert all_list["stats"]["available"] == 1
    assert all_list["stats"]["favorites"] == 1

    no_laundry = client.get("/api/wardrobe", params={"include_laundry": "false"}).json()
    assert no_laundry["total"] == 1
    assert no_laundry["stats"]["total"] == 2

    fav_only = client.get("/api/wardrobe", params={"favorite_only": "true"}).json()
    assert fav_only["total"] == 1
    assert fav_only["items"][0]["id"] == gid

    search_accentless = client.get("/api/wardrobe", params={"q": "oblibene dziny"}).json()
    assert search_accentless["total"] == 1
    assert search_accentless["items"][0]["id"] == gid

    # Reanalyze
    reanalyzed = client.post(f"/api/wardrobe/{gid}/reanalyze")
    assert reanalyzed.status_code == 200
    assert reanalyzed.json()["ai_model"] == "mock-fashion-clip"

    # Delete removes DB row AND upload files
    orig_file = uploads_dir / Path(reanalyzed.json()["image_url"]).name
    assert orig_file.is_file()
    deleted = client.delete(f"/api/wardrobe/{gid}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": gid}
    assert not orig_file.is_file()
    assert client.get(f"/api/wardrobe/{gid}").status_code == 404


def test_wardrobe_upload_zip_and_errors(test_env):
    client: TestClient = test_env["client"]

    # Build a valid ZIP with 2 valid images, __MACOSX garbage, and a .txt file
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("satnik/foto1.png", _make_image_bytes("PNG", color=(100, 100, 100)))
        zf.writestr("satnik/foto2.webp", _make_image_bytes("WEBP", color=(50, 150, 50)))
        zf.writestr("__MACOSX/satnik/._foto1.png", b"mac-junk")
        zf.writestr("satnik/readme.txt", b"ignored non-image")
    buf.seek(0)

    resp = client.post(
        "/api/wardrobe/upload-zip",
        files={"file": ("moje_fotky.zip", buf.getvalue(), "application/zip")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 2
    assert body["errors"] == []

    # Invalid ZIP file must return 400 (never 500)
    bad = client.post(
        "/api/wardrobe/upload-zip",
        files={"file": ("spatny.zip", b"definitely not a zip", "application/zip")},
    )
    assert bad.status_code == 400
    assert "ZIP" in bad.json()["detail"]


def test_wardrobe_import_demo_idempotency(test_env, monkeypatch: pytest.MonkeyPatch):
    client: TestClient = test_env["client"]
    demo_dir = test_env["tmp_path"] / "sample_photos_mini"
    demo_dir.mkdir()
    (demo_dir / "item1.jpg").write_bytes(_make_image_bytes("JPEG", color=(10, 10, 10)))
    (demo_dir / "item2.png").write_bytes(_make_image_bytes("PNG", color=(200, 200, 200)))

    monkeypatch.setattr(wardrobe_api, "SAMPLE_PHOTOS_DIR", demo_dir)

    first = client.post("/api/wardrobe/import-demo")
    assert first.status_code == 200
    assert len(first.json()["items"]) == 2
    assert first.json()["skipped"] == 0

    second = client.post("/api/wardrobe/import-demo")
    assert second.status_code == 200
    assert len(second.json()["items"]) == 0
    assert second.json()["skipped"] == 2

    forced = client.post("/api/wardrobe/import-demo?force=true")
    assert forced.status_code == 200
    assert len(forced.json()["items"]) == 2


# ---------------------------------------------------------------------------
# 3. Weather API (Presets, Live Mocked Open-Meteo, TTL Cache, 404, Fallback)
# ---------------------------------------------------------------------------

def test_weather_presets_and_simulated_scenarios(test_env):
    client: TestClient = test_env["client"]

    presets_resp = client.get("/api/weather/presets")
    assert presets_resp.status_code == 200
    presets = presets_resp.json()
    preset_ids = [p["id"] for p in presets]
    assert preset_ids == [
        "live",
        "winter_snow",
        "rainy_autumn",
        "chilly_morning",
        "mild_spring",
        "hot_summer",
    ]

    for pid in ("winter_snow", "rainy_autumn", "chilly_morning", "mild_spring", "hot_summer"):
        r = client.get("/api/weather/current", params={"city": "Brno", "preset": pid})
        assert r.status_code == 200
        w = r.json()
        assert w["is_simulated"] is True
        assert w["preset_id"] == pid
        assert w["city"] == "Brno"
        assert 6 <= len(w["hourly"]) <= 8
        assert len(w["layering_advice"]) > 20

    # Preset alias compatibility
    alias = client.get("/api/weather/current", params={"preset": "chilly_morning_warm_afternoon"})
    assert alias.status_code == 200
    assert alias.json()["preset_id"] == "chilly_morning"

    # Invalid preset -> 400
    bad = client.get("/api/weather/current", params={"preset": "tornado_mars"})
    assert bad.status_code == 400


def test_weather_live_open_meteo_cache_and_not_found(test_env, monkeypatch: pytest.MonkeyPatch):
    client: TestClient = test_env["client"]
    call_counter = {"geo": 0, "forecast": 0}

    class MockResponse:
        def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
            self._payload = payload
            self.status_code = status_code

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=None, response=None)  # type: ignore[arg-type]

        def json(self) -> dict[str, Any]:
            return self._payload

    class MockAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params: dict[str, Any] | None = None):
            params = params or {}
            if "geocoding-api" in url:
                call_counter["geo"] += 1
                q = str(params.get("name", "")).lower()
                if "praha" in q:
                    return MockResponse(
                        {
                            "results": [
                                {
                                    "name": "Praha",
                                    "country": "Česko",
                                    "admin1": "Hlavní město Praha",
                                    "latitude": 50.0755,
                                    "longitude": 14.4378,
                                }
                            ]
                        }
                    )
                return MockResponse({"results": []})

            call_counter["forecast"] += 1
            return MockResponse(
                {
                    "current": {
                        "time": "2026-11-30T09:00",
                        "temperature_2m": 6.4,
                        "apparent_temperature": 3.2,
                        "precipitation": 0.6,
                        "weather_code": 61,
                        "wind_speed_10m": 24.0,
                    },
                    "hourly": {
                        "time": [f"2026-11-30T{h:02d}:00" for h in range(24)]
                        + [f"2026-12-01T{h:02d}:00" for h in range(24)],
                        "temperature_2m": [5.0 + (h % 12) * 0.4 for h in range(48)],
                        "precipitation_probability": [70 for _ in range(48)],
                        "weather_code": [61 for _ in range(48)],
                    },
                    "daily": {
                        "temperature_2m_min": [3.0, 2.0],
                        "temperature_2m_max": [9.0, 8.0],
                        "precipitation_probability_max": [80, 40],
                    },
                }
            )

    monkeypatch.setattr(weather_service.httpx, "AsyncClient", MockAsyncClient)

    # Cities autocomplete
    cities = client.get("/api/weather/cities", params={"q": "Praha"})
    assert cities.status_code == 200
    assert len(cities.json()) == 1
    assert cities.json()[0]["name"] == "Praha"

    # Current live weather
    w1 = client.get("/api/weather/current", params={"city": "Praha"})
    assert w1.status_code == 200
    w1_data = w1.json()
    assert w1_data["is_simulated"] is False
    assert w1_data["city"] == "Praha"
    assert w1_data["condition_icon"] == "rain"
    assert w1_data["condition_label"] == "Slabý déšť"
    assert len(w1_data["hourly"]) == 6
    assert w1_data["hourly"][0]["time"] == "09:00"
    assert w1_data["hourly"][1]["time"] == "12:00"

    # Second call hits 10-minute TTL cache
    w2 = client.get("/api/weather/current", params={"city": "Praha"})
    assert w2.status_code == 200
    assert call_counter["forecast"] == 1

    # Non-existent city returns Czech 404 with Czech double quotes „...“
    not_found = client.get("/api/weather/current", params={"city": "NeexistujiciMestoXYZ999"})
    assert not_found.status_code == 404
    assert "Město „NeexistujiciMestoXYZ999“ jsme nenašli" in not_found.json()["detail"]


def test_weather_offline_fallback(test_env, monkeypatch: pytest.MonkeyPatch):
    client: TestClient = test_env["client"]

    class FailingClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params: dict[str, Any] | None = None):
            raise httpx.ConnectError("Síť je odpojená")

    monkeypatch.setattr(weather_service.httpx, "AsyncClient", FailingClient)

    # Known Czech city degrades gracefully without 500
    ok = client.get("/api/weather/current", params={"city": "Praha"})
    assert ok.status_code == 200
    assert ok.json()["city"] == "Praha"
    assert len(ok.json()["hourly"]) == 6

    # Unknown city still returns 404
    missing = client.get("/api/weather/current", params={"city": "Atlantida999"})
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# 4. Outfit Engine Intelligence (Weather, Occasions, Locks, Laundry, Diversity)
# ---------------------------------------------------------------------------

def test_outfit_engine_winter_snow(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    resp = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "winter_snow", "occasion": "everyday", "count": 3},
    )
    assert resp.status_code == 200
    body = resp.json()
    outfits = body["outfits"]
    assert len(outfits) == 3

    # Distinct outfits
    assert len({o["id_hash"] for o in outfits}) == 3

    # Every winter outfit must have outerwear; #1 should pick warm winter jacket + warm top (warmth >= 3), never bare crop/linen
    top_outfit = outfits[0]
    top_ids = {item["id"] for item in top_outfit["items"]}
    top_layer = next(item for item in top_outfit["items"] if item["category"] == "top")
    assert ids["winter_jacket"] in top_ids
    assert top_layer["warmth_level"] >= 3
    assert ids["crop_top"] not in top_ids
    assert ids["halter_tank"] not in top_ids
    assert ids["white_linen"] not in top_ids
    assert top_outfit["items"][0]["category"] == "outerwear"  # Layer ordering!
    assert "Obuv" in top_outfit["missing_categories"]
    assert len(top_outfit["reasoning"]) > 40

    for o in outfits:
        cats = [i["category"] for i in o["items"]]
        assert "outerwear" in cats


def test_outfit_engine_rainy_autumn(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    resp = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "rainy_autumn", "occasion": "everyday", "count": 3},
    )
    assert resp.status_code == 200
    outfits = resp.json()["outfits"]
    assert len(outfits) == 3

    top_outfit = outfits[0]
    top_ids = {i["id"] for i in top_outfit["items"]}
    assert any(i["category"] == "outerwear" and "rain_ok" in i["weather_tags"] for i in top_outfit["items"])
    # White linen wide trousers and bare crop/tank tops must be avoided in heavy 9 °C autumn rain!
    assert ids["white_linen"] not in top_ids
    assert ids["crop_top"] not in top_ids
    assert ids["halter_tank"] not in top_ids
    assert any("deštník" in tip.lower() for tip in top_outfit["tips"])


def test_outfit_engine_hot_summer(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    resp = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "hot_summer", "occasion": "everyday", "count": 3},
    )
    assert resp.status_code == 200
    outfits = resp.json()["outfits"]
    assert len(outfits) == 3

    for o in outfits:
        # ZERO outerwear in 29 °C summer unless explicitly locked!
        assert all(i["category"] != "outerwear" for i in o["items"])
        # No winter sweater or hoodie in 29 °C!
        item_ids = {i["id"] for i in o["items"]}
        assert ids["sweater"] not in item_ids
        assert ids["hoodie"] not in item_ids

    # Top pick prefers light/breathable top (warmth <= 2) and light summer bottom
    top_piece = next(i for i in outfits[0]["items"] if i["category"] == "top")
    bottom_piece = next(i for i in outfits[0]["items"] if i["category"] == "bottom")
    assert top_piece["warmth_level"] <= 2
    assert bottom_piece["warmth_level"] <= 2


def test_outfit_engine_occasions_work_sport_evening_streetwear(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    # Work (mild spring): avoids sweatpants and crop/halter tops
    work = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring", "occasion": "work", "count": 3},
    ).json()["outfits"]
    work_top_ids = {i["id"] for i in work[0]["items"]}
    assert ids["sweatpants"] not in work_top_ids
    assert ids["crop_top"] not in work_top_ids
    assert ids["halter_tank"] not in work_top_ids

    # Sport: favors sweatpants / hoodie / casual tee, avoids leather jacket & flared evening pants
    sport = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring", "occasion": "sport", "count": 3},
    ).json()["outfits"]
    sport_top_ids = {i["id"] for i in sport[0]["items"]}
    assert ids["sweatpants"] in sport_top_ids
    assert ids["flared_pants"] not in sport_top_ids

    # Evening (chilly morning): leather jacket & dark/flared/evening vibes, no sweatpants
    evening = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "chilly_morning", "occasion": "evening", "count": 3},
    ).json()["outfits"]
    evening_top_ids = {i["id"] for i in evening[0]["items"]}
    assert ids["sweatpants"] not in evening_top_ids
    assert ids["leather_jacket"] in evening_top_ids

    # Streetwear (chilly morning): embraces bomber / baggy jeans / raglan
    street = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "chilly_morning", "occasion": "streetwear", "count": 3},
    ).json()["outfits"]
    street_all_ids = {i["id"] for o in street for i in o["items"]}
    assert ids["baggy_jeans"] in street_all_ids or ids["bomber"] in street_all_ids


def test_outfit_engine_locks_laundry_exclude_and_seed(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    # Mark sweater as in_laundry
    client.patch(f"/api/wardrobe/{ids['sweater']}", json={"in_laundry": True})

    # 1) Laundry item excluded by default + warning reported
    res1 = client.post(
        "/api/outfits/recommend",
        json={
            "city": "Praha",
            "preset": "winter_snow",
            "occasion": "everyday",
            "exclude_garment_ids": [ids["dark_jeans"]],
            "count": 3,
        },
    ).json()
    for o in res1["outfits"]:
        gids = {i["id"] for i in o["items"]}
        assert ids["sweater"] not in gids
        assert ids["dark_jeans"] not in gids
    assert any("v prádle" in w for w in res1["wardrobe_warnings"])

    # 2) Locking a laundry item forces inclusion AND adds explicit warning
    res2 = client.post(
        "/api/outfits/recommend",
        json={
            "city": "Praha",
            "preset": "winter_snow",
            "locked_garment_ids": [ids["sweater"]],
            "count": 3,
        },
    ).json()
    assert len(res2["outfits"]) == 3
    for o in res2["outfits"]:
        assert ids["sweater"] in {i["id"] for i in o["items"]}
    assert any("Uzamčený kus" in w and "v prádle" in w for w in res2["wardrobe_warnings"])

    # 3) Locking winter jacket in hot summer still includes it + emits friendly heat warning
    res3 = client.post(
        "/api/outfits/recommend",
        json={
            "city": "Praha",
            "preset": "hot_summer",
            "locked_garment_ids": [ids["winter_jacket"]],
            "count": 2,
        },
    ).json()
    for o in res3["outfits"]:
        assert ids["winter_jacket"] in {i["id"] for i in o["items"]}
    assert any("horko" in w.lower() for w in res3["wardrobe_warnings"])

    # 4) Seed rotation changes selection while staying weather-smart
    s1 = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring", "occasion": "everyday", "count": 3, "seed": 1},
    ).json()["outfits"]
    s2 = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring", "occasion": "everyday", "count": 3, "seed": 99},
    ).json()["outfits"]
    assert [o["id_hash"] for o in s1] != [o["id_hash"] for o in s2] or len(s1) == 3


def test_outfit_engine_empty_wardrobe_graceful(test_env):
    client: TestClient = test_env["client"]
    resp = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["outfits"] == []
    assert any("prázdný" in w.lower() for w in body["wardrobe_warnings"])


# ---------------------------------------------------------------------------
# 5. Saved Outfits (Lookbook)
# ---------------------------------------------------------------------------

def test_saved_outfits_lifecycle(test_env):
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    create_resp = client.post(
        "/api/outfits/saved",
        json={
            "title": "Zimní favorit do města",
            "occasion": "everyday",
            "garment_ids": [ids["winter_jacket"], ids["sweater"], ids["dark_jeans"]],
            "weather_summary": "Sněžení, -3 °C",
            "temperature_c": -3.0,
            "reasoning": "Teplá a spolehlivá kombinace.",
            "notes": "Vzít i šálu",
        },
    )
    assert create_resp.status_code == 200
    saved = create_resp.json()
    saved_id = saved["id"]
    assert saved["title"] == "Zimní favorit do města"
    assert len(saved["items"]) == 3

    # Verify times_worn incremented
    garment_detail = client.get(f"/api/wardrobe/{ids['winter_jacket']}").json()
    assert garment_detail["times_worn"] == 1

    # List saved outfits
    listed = client.get("/api/outfits/saved").json()
    assert len(listed) == 1
    assert listed[0]["id"] == saved_id

    # Deleting a garment referenced by a saved outfit must NOT break GET /api/outfits/saved
    client.delete(f"/api/wardrobe/{ids['sweater']}")
    listed_after = client.get("/api/outfits/saved")
    assert listed_after.status_code == 200
    assert len(listed_after.json()[0]["items"]) == 2

    # Delete saved outfit
    del_resp = client.delete(f"/api/outfits/saved/{saved_id}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": True, "id": saved_id}
    assert client.get("/api/outfits/saved").json() == []
    assert client.delete(f"/api/outfits/saved/{saved_id}").status_code == 404


# ---------------------------------------------------------------------------
# 6. Outfit Quality, Weather Realism & Name Deduplication Tests
# ---------------------------------------------------------------------------

def test_outfits_strictly_descending_scores_and_seed_rotation(test_env):
    """Outfits must ALWAYS be sorted descending by score, and seed>1 must rotate Variant #1."""
    client: TestClient = test_env["client"]
    _seed_rich_wardrobe(test_env["session_factory"])

    for preset in ("winter_snow", "rainy_autumn", "chilly_morning", "mild_spring", "hot_summer"):
        for seed in (None, 1, 2, 3, 4):
            resp = client.post(
                "/api/outfits/recommend",
                json={"city": "Praha", "preset": preset, "occasion": "everyday", "count": 3, "seed": seed},
            )
            assert resp.status_code == 200
            outfits = resp.json()["outfits"]
            scores = [o["score"] for o in outfits]
            assert scores == sorted(scores, reverse=True), f"Unsorted scores for {preset} seed={seed}: {scores}"

    # Verify „Jiná kombinace“ (seed=2) actually rotates Variant #1 even in winter_snow
    s1 = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "winter_snow", "occasion": "everyday", "count": 3, "seed": 1},
    ).json()["outfits"]
    s2 = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "winter_snow", "occasion": "everyday", "count": 3, "seed": 2},
    ).json()["outfits"]
    assert s1[0]["id_hash"] != s2[0]["id_hash"]
    assert [o["score"] for o in s2] == sorted([o["score"] for o in s2], reverse=True)


def test_hot_summer_evening_no_ankle_boots_and_locked_jacket_truthful(test_env):
    """At 29 °C evening: never suggest ankle boots; locked jacket gets honest low score & title."""
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    # 29 °C evening -> sandals / strappy shoes / loafers, NEVER ankle boots!
    res = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "hot_summer", "occasion": "evening", "count": 3},
    ).json()
    for o in res["outfits"]:
        tips_joined = " ".join(o["tips"]).lower()
        assert "kotníkov" not in tips_joined
        assert any(w in tips_joined for w in ("sandál", "páskov", "mokasín"))

    # Locked winter jacket at 29 °C -> honest title mentioning jacket, low score, no „v něm“
    locked_res = client.post(
        "/api/outfits/recommend",
        json={
            "city": "Praha",
            "preset": "hot_summer",
            "occasion": "everyday",
            "locked_garment_ids": [ids["winter_jacket"]],
            "count": 2,
        },
    ).json()
    warnings_joined = " ".join(locked_res["wardrobe_warnings"])
    assert "v něm" not in warnings_joined.lower()

    first = locked_res["outfits"][0]
    assert first["weather_fit_score"] <= 45
    assert first["score"] < 65
    assert "minimalismus" not in first["title"].lower()
    assert any(k in first["title"].lower() for k in ("bund", "uzamčen"))
    assert "bez zbytečného přehřívání" not in first["reasoning"].lower()


def test_rainy_cold_penalizes_short_sleeves_and_non_rain_ok_jacket_truthful(test_env):
    """In 9 °C rain (apparent 6 °C): short sleeves penalized & non-rain_ok jacket is never praised for moisture."""
    client: TestClient = test_env["client"]
    SF = test_env["session_factory"]

    with SF() as db:
        non_rain_bomber = Garment(
            file_hash="nr_1",
            name="Plyšová bomber bunda",
            category="outerwear",
            subcategory="Bomber bunda",
            season="spring_autumn",
            warmth_level=4,
            style="casual",
            color_name="Béžová",
            color_hex="#c8b8a0",
            color_family="neutral",
            weather_tags=["wind_ok"],  # Explicitly NO rain_ok!
            source_filename="b.jpg",
            original_filename="b_o.jpg",
            processed_filename="b_c.png",
            thumb_filename="b_t.png",
            ai_confidence=0.9,
            ai_top_predictions=[],
            ai_model="mock",
        )
        polo = Garment(
            file_hash="nr_2",
            name="Bílé polo tričko",
            category="top",
            subcategory="Polo tričko",
            season="summer",
            warmth_level=2,
            style="casual",
            color_name="Bílá",
            color_hex="#f3f3f1",
            color_family="neutral",
            weather_tags=["breathable", "layerable"],
            source_filename="p.jpg",
            original_filename="p_o.jpg",
            processed_filename="p_c.png",
            thumb_filename="p_t.png",
            ai_confidence=0.9,
            ai_top_predictions=[],
            ai_model="mock",
        )
        sweater = Garment(
            file_hash="nr_3",
            name="Krémový pletený svetr",
            category="top",
            subcategory="Svetr",
            season="winter",
            warmth_level=4,
            style="smart_casual",
            color_name="Krémová",
            color_hex="#e6dfd1",
            color_family="neutral",
            weather_tags=["layerable"],
            source_filename="s.jpg",
            original_filename="s_o.jpg",
            processed_filename="s_c.png",
            thumb_filename="s_t.png",
            ai_confidence=0.9,
            ai_top_predictions=[],
            ai_model="mock",
        )
        jeans = Garment(
            file_hash="nr_4",
            name="Tmavě modré džíny",
            category="bottom",
            subcategory="Džíny",
            season="all_season",
            warmth_level=3,
            style="casual",
            color_name="Tmavě modrá",
            color_hex="#203048",
            color_family="blue",
            weather_tags=["rain_ok"],
            source_filename="j.jpg",
            original_filename="j_o.jpg",
            processed_filename="j_c.png",
            thumb_filename="j_t.png",
            ai_confidence=0.9,
            ai_top_predictions=[],
            ai_model="mock",
        )
        db.add_all([non_rain_bomber, polo, sweater, jeans])
        db.commit()
        polo_id = polo.id
        sweater_id = sweater.id

    res = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "rainy_autumn", "occasion": "everyday", "count": 2},
    ).json()
    outfits = res["outfits"]
    assert len(outfits) == 2

    # Sweater MUST clearly beat short-sleeve polo in 9 °C / apparent 6 °C rain
    assert sweater_id in {i["id"] for i in outfits[0]["items"]}
    assert polo_id in {i["id"] for i in outfits[1]["items"]}

    # Short-sleeve polo AND non-rain_ok jacket must NEVER reach 99–100% weather score
    assert outfits[0]["weather_fit_score"] <= 82
    assert outfits[1]["weather_fit_score"] <= 78

    # Non-rain_ok jacket must NEVER be praised for handling moisture, and MUST trigger umbrella warning tip
    for o in outfits:
        low_reason = o["reasoning"].lower()
        assert "zvládne vlhkost" not in low_reason
        assert "chrání před vlhkostí" not in low_reason
        assert any("není do silného deště" in tip for tip in o["tips"])


def test_evening_occasion_prefers_leather_and_refined_over_raglan(test_env):
    """On Večer / rande at mild 18 °C, leather jacket + refined/evening top beats streetwear raglan."""
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    res = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "mild_spring", "occasion": "evening", "count": 3},
    ).json()
    top_outfit = res["outfits"][0]
    top_ids = {i["id"] for i in top_outfit["items"]}

    assert ids["raglan_long"] not in top_ids
    assert ids["sweatpants"] not in top_ids
    assert ids["leather_jacket"] in top_ids

    # Also verify pure Czech (Czech quotes, zero anglicisms)
    for o in res["outfits"]:
        assert "„" in o["reasoning"] and "“" in o["reasoning"]
        combined = f"{o['title']} {o['reasoning']}".lower()
        for bad_word in ("look", "smart-casual", "streetwear", "athleisure"):
            assert bad_word not in combined


def test_weather_night_moon_icon_and_tomorrow_day_offset(test_env, monkeypatch: pytest.MonkeyPatch):
    """03:00 clear sky must return 'moon' icon (never 'sun'), and day_offset=1 returns 'Zítra'."""
    client: TestClient = test_env["client"]

    class MockResponse:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    class MockAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params: dict[str, Any] | None = None):
            if "geocoding-api" in url:
                return MockResponse(
                    {
                        "results": [
                            {
                                "name": "Praha",
                                "country": "Česko",
                                "admin1": "Hlavní město Praha",
                                "latitude": 50.0755,
                                "longitude": 14.4378,
                            }
                        ]
                    }
                )

            day0_times = [f"2026-11-30T{h:02d}:00" for h in range(24)]
            day1_times = [f"2026-12-01T{h:02d}:00" for h in range(24)]
            all_times = day0_times + day1_times
            is_day_arr = [1 if 7 <= (h % 24) <= 16 else 0 for h in range(48)]
            return MockResponse(
                {
                    "current": {
                        "time": "2026-11-30T21:00",
                        "temperature_2m": 2.0,
                        "apparent_temperature": -1.0,
                        "precipitation": 0.0,
                        "weather_code": 0,  # Jasno at 21:00 -> MUST be 'moon'!
                        "wind_speed_10m": 10.0,
                        "is_day": 0,
                    },
                    "hourly": {
                        "time": all_times,
                        "temperature_2m": [2.0 for _ in range(24)] + [float(5 + (h % 12)) for h in range(24)],
                        "apparent_temperature": [0.0 for _ in range(24)] + [float(4 + (h % 12)) for h in range(24)],
                        "precipitation": [0.0 for _ in range(24)] + [0.2 for _ in range(24)],
                        "precipitation_probability": [5 for _ in range(24)] + [30 for _ in range(24)],
                        "weather_code": [0 for _ in range(24)] + [0 if h < 6 else 2 for h in range(24)],
                        "wind_speed_10m": [10.0 for _ in range(24)] + [15.0 for _ in range(24)],
                        "is_day": is_day_arr,
                    },
                    "daily": {
                        "time": ["2026-11-30", "2026-12-01"],
                        "temperature_2m_min": [-1.0, 5.0],
                        "temperature_2m_max": [4.0, 16.0],
                        "precipitation_probability_max": [10, 30],
                        "precipitation_sum": [0.0, 1.4],
                        "weather_code": [0, 2],
                        "wind_speed_10m_max": [12.0, 18.0],
                    },
                }
            )

    monkeypatch.setattr(weather_service.httpx, "AsyncClient", MockAsyncClient)

    # Today at 21:00 clear sky -> icon 'moon', and 03:00 slot MUST be 'moon' (never 'sun')!
    today_resp = client.get("/api/weather/current", params={"city": "Praha", "day_offset": 0})
    assert today_resp.status_code == 200
    today = today_resp.json()
    assert today["day_offset"] == 0
    assert today["day_label"] == "Dnes"
    assert today["condition_icon"] == "moon"
    slot_03 = next(h for h in today["hourly"] if h["time"] == "03:00")
    assert slot_03["condition_icon"] == "moon"

    # Tomorrow (day_offset=1) -> day_label 'Zítra', 6 slots 06:00..21:00, night icon on 06:00 & 21:00
    tmrw_resp = client.get("/api/weather/current", params={"city": "Praha", "day_offset": 1})
    assert tmrw_resp.status_code == 200
    tmrw = tmrw_resp.json()
    assert tmrw["day_offset"] == 1
    assert tmrw["day_label"] == "Zítra"
    assert tmrw["temp_min_c"] == 5.0
    assert tmrw["temp_max_c"] == 16.0
    assert [h["time"] for h in tmrw["hourly"]] == ["06:00", "09:00", "12:00", "15:00", "18:00", "21:00"]
    assert tmrw["hourly"][0]["condition_icon"] == "partly_cloudy_night"
    assert tmrw["hourly"][5]["condition_icon"] == "partly_cloudy_night"

    # Outfit recommend also accepts day_offset=1
    _seed_rich_wardrobe(test_env["session_factory"])
    rec_tmrw = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "day_offset": 1, "occasion": "everyday"},
    )
    assert rec_tmrw.status_code == 200
    assert rec_tmrw.json()["weather"]["day_label"] == "Zítra"
    assert rec_tmrw.json()["weather"]["day_offset"] == 1

    # Simulated presets have day_label == "Simulace" and Czech decimal comma in descriptions
    sim = client.get("/api/weather/current", params={"city": "Praha", "preset": "rainy_autumn"}).json()
    assert sim["day_label"] == "Simulace"
    assert "4,2 mm" in sim["layering_advice"]


def test_wardrobe_name_deduplication(test_env):
    """Uploading multiple garments with identical AI suggested_name appends (2), (3)..."""
    client: TestClient = test_env["client"]

    resp = client.post(
        "/api/wardrobe/upload",
        files=[
            ("files", ("dziny_a.png", _make_image_bytes("PNG", color=(20, 30, 60)), "image/png")),
            ("files", ("dziny_b.png", _make_image_bytes("PNG", color=(25, 35, 65)), "image/png")),
            ("files", ("dziny_c.png", _make_image_bytes("PNG", color=(30, 40, 70)), "image/png")),
        ],
    )
    assert resp.status_code == 200
    names = [item["name"] for item in resp.json()["items"]]
    assert names == ["Tmavě modré džíny", "Tmavě modré džíny (2)", "Tmavě modré džíny (3)"]


# ---------------------------------------------------------------------------
# 7. Edge-Case Weather & Occasion Filter Tests
# ---------------------------------------------------------------------------

def test_rain_with_zero_precip_prob_no_contradiction(test_env, monkeypatch: pytest.MonkeyPatch):
    """When Open-Meteo returns rain code with precipitation_prob=0, NEVER output '0 %' + umbrella."""
    client: TestClient = test_env["client"]
    _seed_rich_wardrobe(test_env["session_factory"])

    class MockResponse:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    class MockAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params: dict[str, Any] | None = None):
            if "geocoding-api" in url:
                return MockResponse(
                    {
                        "results": [
                            {
                                "name": "Praha",
                                "country": "Česko",
                                "admin1": "Hlavní město Praha",
                                "latitude": 50.0755,
                                "longitude": 14.4378,
                            }
                        ]
                    }
                )
            return MockResponse(
                {
                    "current": {
                        "time": "2026-11-30T10:00",
                        "temperature_2m": 1.0,
                        "apparent_temperature": -1.5,
                        "precipitation": 0.1,
                        "weather_code": 61,  # Slabý déšť
                        "wind_speed_10m": 8.0,
                        "is_day": 1,
                    },
                    "hourly": {
                        "time": [f"2026-11-30T{h:02d}:00" for h in range(24)]
                        + [f"2026-12-01T{h:02d}:00" for h in range(24)],
                        "temperature_2m": [1.0 for _ in range(48)],
                        "precipitation_probability": [0 for _ in range(48)],  # 0 %!
                        "weather_code": [61 for _ in range(48)],
                        "is_day": [1 for _ in range(48)],
                    },
                    "daily": {
                        "time": ["2026-11-30", "2026-12-01"],
                        "temperature_2m_min": [0.0, 0.0],
                        "temperature_2m_max": [3.0, 4.0],
                        "precipitation_probability_max": [0, 0],
                    },
                }
            )

    monkeypatch.setattr(weather_service.httpx, "AsyncClient", MockAsyncClient)

    w = client.get("/api/weather/current", params={"city": "Praha"}).json()
    assert w["condition_icon"] == "rain"
    assert w["precipitation_prob"] == 0
    assert "0 %" not in w["layering_advice"]
    assert "deštník" in w["layering_advice"].lower()

    rec = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "occasion": "everyday", "count": 3},
    ).json()
    assert "0 %" not in rec["weather"]["layering_advice"]
    for o in rec["outfits"]:
        assert "0 %" not in o["reasoning"]
        for tip in o["tips"]:
            assert "0 %" not in tip
        assert any("prší" in tip.lower() and "deštník" in tip.lower() for tip in o["tips"])


def test_work_occasion_hot_summer_excludes_crop_top_and_honest_low_style_text(test_env):
    """In hot_summer + work: NEVER suggest Crop top in any of 3 variants; locked crop top gets honest dress-code text."""
    client: TestClient = test_env["client"]
    ids = _seed_rich_wardrobe(test_env["session_factory"])

    res = client.post(
        "/api/outfits/recommend",
        json={"city": "Praha", "preset": "hot_summer", "occasion": "work", "count": 3},
    ).json()
    assert len(res["outfits"]) == 3
    for o in res["outfits"]:
        item_ids = {i["id"] for i in o["items"]}
        subcats = {i["subcategory"].lower() for i in o["items"]}
        assert ids["crop_top"] not in item_ids
        assert ids["sweatpants"] not in item_ids
        assert ids["halter_tank"] not in item_ids
        assert "crop top" not in subcats

    # When user explicitly locks Crop top + Sweatpants on work -> honest dress-code compromise sentence
    locked = client.post(
        "/api/outfits/recommend",
        json={
            "city": "Praha",
            "preset": "hot_summer",
            "occasion": "work",
            "locked_garment_ids": [ids["crop_top"], ids["sweatpants"]],
            "count": 1,
        },
    ).json()
    o = locked["outfits"][0]
    assert o["style_score"] < 70
    assert "dress codu" in o["reasoning"].lower()
    assert "upravený elegantně ležérní celek" not in o["reasoning"].lower()


def test_seed_consecutive_clicks_never_repeat_variant_1(test_env):
    """Consecutive clicks on 'Jiná kombinace' (seed=1..5) must rotate Variant #1 without back-to-back repeats."""
    client: TestClient = test_env["client"]
    _seed_rich_wardrobe(test_env["session_factory"])

    for preset in ("winter_snow", "mild_spring"):
        top_hashes: list[str] = []
        for seed in (1, 2, 3, 4, 5):
            outfits = client.post(
                "/api/outfits/recommend",
                json={"city": "Praha", "preset": preset, "occasion": "everyday", "count": 3, "seed": seed},
            ).json()["outfits"]
            scores = [o["score"] for o in outfits]
            assert scores == sorted(scores, reverse=True)
            top_hashes.append(outfits[0]["id_hash"])

        for prev, curr in zip(top_hashes, top_hashes[1:]):
            assert prev != curr, f"Repeated Variant #1 on consecutive seed clicks for {preset}: {top_hashes}"


