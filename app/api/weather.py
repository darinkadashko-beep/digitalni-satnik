from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.config import DEFAULT_CITY
from app.schemas import CityOption, WeatherPreset, WeatherReport
from app.services.weather import (
    CityNotFoundError,
    InvalidPresetError,
    get_weather,
    get_weather_presets,
    search_cities,
)

router = APIRouter(prefix="/api/weather", tags=["weather"])


@router.get("/cities", response_model=list[CityOption])
async def autocomplete_cities(
    q: str = Query(default="", max_length=100),
) -> list[CityOption]:
    return await search_cities(q)


@router.get("/presets", response_model=list[WeatherPreset])
def list_weather_presets() -> list[WeatherPreset]:
    return get_weather_presets()


@router.get("/current", response_model=WeatherReport)
async def current_weather(
    city: str = Query(default=DEFAULT_CITY, max_length=100),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    preset: Optional[str] = Query(default=None, max_length=64),
    day_offset: int = Query(default=0, ge=0, le=1),
) -> WeatherReport:
    try:
        return await get_weather(
            city=city,
            lat=lat,
            lon=lon,
            preset=preset,
            day_offset=day_offset,
        )
    except CityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidPresetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
