from __future__ import annotations

import logging
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.config import DEFAULT_CITY
from app.schemas import CityOption, WeatherHourlyPoint, WeatherPreset, WeatherReport

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL_SECONDS = 600  # 10 minut
HTTP_TIMEOUT_SECONDS = 8.0


class CityNotFoundError(Exception):
    """Raised when a requested city cannot be resolved via Open-Meteo Geocoding."""

    def __init__(self, city: str) -> None:
        self.city = city
        super().__init__(
            f"Město „{city}“ jsme nenašli. Zkuste např. Praha, Brno, Ostrava nebo Londýn."
        )


class InvalidPresetError(Exception):
    """Raised when an unknown weather preset is requested."""

    def __init__(self, preset_id: str) -> None:
        self.preset_id = preset_id
        super().__init__(
            f"Neznámý scénář počasí „{preset_id}“. Zkuste např. live, winter_snow, rainy_autumn, chilly_morning, mild_spring nebo hot_summer."
        )


# In-memory TTL cache: key -> (expires_monotonic, payload)
_geo_cache: dict[str, tuple[float, list[CityOption]]] = {}
_forecast_cache: dict[str, tuple[float, WeatherReport]] = {}


def clear_weather_cache() -> None:
    """Clear both geocoding and forecast TTL caches."""
    _geo_cache.clear()
    _forecast_cache.clear()


def _normalize_text(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value.strip().lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def format_cz_number(value: float, decimals: int = 1) -> str:
    """Format a number with Czech decimal comma (e.g. 4.2 -> '4,2')."""
    rounded = round(float(value), decimals)
    if decimals <= 0:
        return str(int(round(rounded)))
    return f"{rounded:.{decimals}f}".replace(".", ",")


def _parse_hour_from_time_str(time_str: str) -> Optional[int]:
    """Extract integer hour 0..23 from 'HH:MM' or ISO 'YYYY-MM-DDTHH:MM'."""
    text = (time_str or "").strip()
    if len(text) >= 16 and "T" in text:
        hh_part = text[11:13]
    elif len(text) >= 2 and ":" in text:
        hh_part = text.split(":", 1)[0]
    else:
        return None
    try:
        hour = int(hh_part)
        return hour if 0 <= hour <= 23 else None
    except ValueError:
        return None


def apply_day_night_icon(
    icon: str,
    is_day: Optional[int] = None,
    hour: Optional[int] = None,
) -> str:
    """Never show daytime sun icons during night hours; map to 'moon' or 'partly_cloudy_night'."""
    is_night = False
    if is_day is not None:
        try:
            is_night = int(is_day) == 0
        except (TypeError, ValueError):
            is_night = False
    if hour is not None and (hour >= 20 or hour < 6):
        is_night = True

    if not is_night:
        return icon
    if icon == "sun":
        return "moon"
    if icon == "partly_cloudy":
        return "partly_cloudy_night"
    return icon


# Fallback cities used strictly when Open-Meteo is unreachable or for fast preset coords.
_FALLBACK_CITIES: dict[str, CityOption] = {
    "praha": CityOption(
        name="Praha",
        country="Česko",
        admin1="Hlavní město Praha",
        latitude=50.0755,
        longitude=14.4378,
        display_name="Praha, Česko",
    ),
    "prague": CityOption(
        name="Praha",
        country="Česko",
        admin1="Hlavní město Praha",
        latitude=50.0755,
        longitude=14.4378,
        display_name="Praha, Česko",
    ),
    "brno": CityOption(
        name="Brno",
        country="Česko",
        admin1="Jihomoravský kraj",
        latitude=49.1951,
        longitude=16.6068,
        display_name="Brno, Jihomoravský kraj, Česko",
    ),
    "ostrava": CityOption(
        name="Ostrava",
        country="Česko",
        admin1="Moravskoslezský kraj",
        latitude=49.8209,
        longitude=18.2625,
        display_name="Ostrava, Moravskoslezský kraj, Česko",
    ),
    "plzen": CityOption(
        name="Plzeň",
        country="Česko",
        admin1="Plzeňský kraj",
        latitude=49.7384,
        longitude=13.3736,
        display_name="Plzeň, Plzeňský kraj, Česko",
    ),
    "liberec": CityOption(
        name="Liberec",
        country="Česko",
        admin1="Liberecký kraj",
        latitude=50.7663,
        longitude=15.0543,
        display_name="Liberec, Liberecký kraj, Česko",
    ),
    "olomouc": CityOption(
        name="Olomouc",
        country="Česko",
        admin1="Olomoucký kraj",
        latitude=49.5938,
        longitude=17.2509,
        display_name="Olomouc, Olomoucký kraj, Česko",
    ),
    "ceske budejovice": CityOption(
        name="České Budějovice",
        country="Česko",
        admin1="Jihočeský kraj",
        latitude=48.9745,
        longitude=14.4743,
        display_name="České Budějovice, Jihočeský kraj, Česko",
    ),
    "hradec kralove": CityOption(
        name="Hradec Králové",
        country="Česko",
        admin1="Královéhradecký kraj",
        latitude=50.2104,
        longitude=15.8252,
        display_name="Hradec Králové, Královéhradecký kraj, Česko",
    ),
    "pardubice": CityOption(
        name="Pardubice",
        country="Česko",
        admin1="Pardubický kraj",
        latitude=50.0343,
        longitude=15.7812,
        display_name="Pardubice, Pardubický kraj, Česko",
    ),
    "zlin": CityOption(
        name="Zlín",
        country="Česko",
        admin1="Zlínský kraj",
        latitude=49.2244,
        longitude=17.6628,
        display_name="Zlín, Zlínský kraj, Česko",
    ),
    "bratislava": CityOption(
        name="Bratislava",
        country="Slovensko",
        admin1="Bratislavský kraj",
        latitude=48.1486,
        longitude=17.1077,
        display_name="Bratislava, Slovensko",
    ),
    "viden": CityOption(
        name="Vídeň",
        country="Rakousko",
        admin1="Vídeň",
        latitude=48.2082,
        longitude=16.3738,
        display_name="Vídeň, Rakousko",
    ),
    "vienna": CityOption(
        name="Vídeň",
        country="Rakousko",
        admin1="Vídeň",
        latitude=48.2082,
        longitude=16.3738,
        display_name="Vídeň, Rakousko",
    ),
    "londyn": CityOption(
        name="Londýn",
        country="Spojené království",
        admin1="Anglie",
        latitude=51.5072,
        longitude=-0.1276,
        display_name="Londýn, Spojené království",
    ),
    "london": CityOption(
        name="Londýn",
        country="Spojené království",
        admin1="Anglie",
        latitude=51.5072,
        longitude=-0.1276,
        display_name="Londýn, Spojené království",
    ),
    "berlin": CityOption(
        name="Berlín",
        country="Německo",
        admin1="Berlín",
        latitude=52.5200,
        longitude=13.4050,
        display_name="Berlín, Německo",
    ),
    "pariz": CityOption(
        name="Paříž",
        country="Francie",
        admin1="Île-de-France",
        latitude=48.8566,
        longitude=2.3522,
        display_name="Paříž, Francie",
    ),
    "paris": CityOption(
        name="Paříž",
        country="Francie",
        admin1="Île-de-France",
        latitude=48.8566,
        longitude=2.3522,
        display_name="Paříž, Francie",
    ),
}


def decode_wmo_weather(code: int) -> tuple[str, str]:
    """Map WMO weather code to Czech description and daytime icon slug."""
    if code == 0:
        return ("Jasno", "sun")
    if code == 1:
        return ("Převážně jasno", "sun")
    if code == 2:
        return ("Polojasno", "partly_cloudy")
    if code == 3:
        return ("Zataženo", "cloudy")
    if code in (45, 48):
        return ("Mlha", "fog")
    if code in (51, 53, 55):
        return ("Mrholení", "rain")
    if code in (56, 57):
        return ("Mrznoucí mrholení", "rain")
    if code == 61:
        return ("Slabý déšť", "rain")
    if code == 63:
        return ("Déšť", "rain")
    if code == 65:
        return ("Silný déšť", "rain")
    if code in (66, 67):
        return ("Mrznoucí déšť", "rain")
    if code == 71:
        return ("Slabé sněžení", "snow")
    if code == 73:
        return ("Sněžení", "snow")
    if code == 75:
        return ("Silné sněžení", "snow")
    if code == 77:
        return ("Sněhová zrna", "snow")
    if code == 80:
        return ("Slabé přeháňky", "rain")
    if code == 81:
        return ("Dešťové přeháňky", "rain")
    if code == 82:
        return ("Prudké přeháňky", "rain")
    if code in (85, 86):
        return ("Sněhové přeháňky", "snow")
    if code == 95:
        return ("Bouřka", "storm")
    if code in (96, 99):
        return ("Bouřka s krupobitím", "storm")
    return ("Proměnlivo", "partly_cloudy")


def build_layering_advice(
    temperature_c: float,
    apparent_temp_c: float,
    temp_min_c: float,
    temp_max_c: float,
    precipitation_prob: int,
    wind_speed_kmh: float,
    condition_icon: str,
    precipitation_mm: float = 0.0,
    day_offset: int = 0,
) -> str:
    """Build practical Czech advice on clothing layers based on weather conditions."""
    eff_temp = min(temperature_c, apparent_temp_c)
    swing = temp_max_c - temp_min_c
    is_rainy = precipitation_prob >= 45 or condition_icon in {"rain", "storm"}
    is_snowy = condition_icon == "snow"
    is_windy = wind_speed_kmh >= 20.0
    prefix = "Zítra " if day_offset == 1 else ""

    parts: list[str] = []

    if is_snowy or eff_temp <= 2.0:
        parts.append(
            f"{prefix}mrzne (pocitově {apparent_temp_c:.0f} °C) — nutná teplá zimní bunda, hřejivý svetr nebo dlouhý rukáv a pevné kalhoty."
            if prefix
            else f"Venku mrzne (pocitově {apparent_temp_c:.0f} °C) — nutná teplá zimní bunda, hřejivý svetr nebo dlouhý rukáv a pevné kalhoty."
        )
    elif eff_temp < 8.0:
        parts.append(
            f"{prefix}bude chladno (pocitově {apparent_temp_c:.0f} °C) — oblékněte teplou bundu a pod ni svetr nebo vrstvený dlouhý rukáv."
            if prefix
            else f"Je chladno (pocitově {apparent_temp_c:.0f} °C) — oblékněte teplou bundu a pod ni svetr nebo vrstvený dlouhý rukáv."
        )
    elif swing >= 9.0 and temp_min_c <= 10.0 and temp_max_c >= 15.0:
        parts.append(
            f"{prefix}ráno jen {temp_min_c:.0f} °C, odpoledne až {temp_max_c:.0f} °C — doporučujeme chytré vrstvení s bundou nebo svetrem, které přes den snadno sundáte."
            if prefix
            else f"Ráno jen {temp_min_c:.0f} °C, odpoledne až {temp_max_c:.0f} °C — doporučujeme chytré vrstvení s bundou nebo svetrem, které přes den snadno sundáte."
        )
    elif eff_temp < 15.0:
        if is_rainy:
            mm_note = f" (srážky {format_cz_number(precipitation_mm, 1)} mm)" if precipitation_mm >= 0.5 else ""
            parts.append(
                f"{prefix}bude chladněji a deštivo ({temperature_c:.0f} °C{mm_note}) — sáhněte po nepromokavé bundě, dlouhém rukávu a tmavších kalhotách."
                if prefix
                else f"Chladnější a deštivo ({temperature_c:.0f} °C{mm_note}) — sáhněte po nepromokavé bundě, dlouhém rukávu a tmavších kalhotách."
            )
        else:
            parts.append(
                f"{prefix}čekejte svěží počasí ({temperature_c:.0f} °C) — ideální na přechodovou bundu nebo koženou bundu přes tričko či lehký svetr."
                if prefix
                else f"Svěží počasí ({temperature_c:.0f} °C) — ideální na přechodovou bundu nebo koženou bundu přes tričko či lehký svetr."
            )
    elif eff_temp < 23.0:
        if temp_min_c < 12.0:
            parts.append(
                f"{prefix}přes den příjemných {temperature_c:.0f} °C, ale ráno či večer klesne teplota k {temp_min_c:.0f} °C — lehká vrstva navíc se bude hodit."
                if prefix
                else f"Přes den příjemných {temperature_c:.0f} °C, ale ráno či večer klesne teplota k {temp_min_c:.0f} °C — lehká vrstva navíc se bude hodit."
            )
        else:
            parts.append(
                f"{prefix}příjemných {temperature_c:.0f} °C — vystačíte si s lehkým vrchním dílem, tričkem nebo tenkým svetrem bez těžké bundy."
                if prefix
                else f"Příjemných {temperature_c:.0f} °C — vystačíte si s lehkým vrchním dílem, tričkem nebo tenkým svetrem bez těžké bundy."
            )
    else:
        parts.append(
            f"{prefix}letní vedro ({temperature_c:.0f} °C) — vsaďte na vzdušné prodyšné kousky bez bundy, světlé barvy a lehké spodní díly."
            if prefix
            else f"Letní vedro ({temperature_c:.0f} °C) — vsaďte na vzdušné prodyšné kousky bez bundy, světlé barvy a lehké spodní díly."
        )

    if is_rainy and "dešt" not in parts[0].lower() and not is_snowy:
        mm_suffix = f" ({format_cz_number(precipitation_mm, 1)} mm)" if precipitation_mm >= 0.5 else ""
        if precipitation_prob >= 20:
            parts.append(
                f"Šance na déšť je {precipitation_prob} %{mm_suffix}, přibalte deštník a raději vynechejte světlé plátěné kalhoty."
            )
        else:
            parts.append(
                f"Aktuálně venku prší{mm_suffix} — přibalte deštník a nepromokavou vrstvu."
            )
    elif is_snowy:
        mm_suffix = f" ({format_cz_number(precipitation_mm, 1)} mm)" if precipitation_mm >= 0.5 else ""
        parts.append(
            f"Kvůli sněhu{mm_suffix} a mokru se vyplatí pevnější tmavé kalhoty a nepromokavá svrchní vrstva."
        )

    if is_windy:
        parts.append(f"Fouká čerstvý vítr ({wind_speed_kmh:.0f} km/h), svrchní vrstva proti větru přijde vhod.")

    return " ".join(parts)


# Simulated weather preset definitions
_PRESET_SPECS: dict[str, dict[str, Any]] = {
    "winter_snow": {
        "label": "Zimní mráz a sníh",
        "description": "-3 °C, pocitově -7 °C, 80 % sněžení (2,4 mm), vítr 22 km/h",
        "temperature_c": -3.0,
        "apparent_temp_c": -7.0,
        "temp_min_c": -6.0,
        "temp_max_c": 0.0,
        "precipitation_prob": 80,
        "precipitation_mm": 2.4,
        "wind_speed_kmh": 22.0,
        "weather_code": 73,
        "hourly": [
            ("09:00", -5.0, 75, "snow"),
            ("12:00", -3.0, 80, "snow"),
            ("15:00", -1.0, 70, "snow"),
            ("18:00", -3.0, 80, "snow"),
            ("21:00", -5.0, 65, "cloudy"),
            ("00:00", -6.0, 50, "cloudy"),
        ],
    },
    "rainy_autumn": {
        "label": "Deštivý podzim",
        "description": "9 °C, pocitově 6 °C, 85 % déšť (4,2 mm), vítr 28 km/h",
        "temperature_c": 9.0,
        "apparent_temp_c": 6.0,
        "temp_min_c": 7.0,
        "temp_max_c": 11.0,
        "precipitation_prob": 85,
        "precipitation_mm": 4.2,
        "wind_speed_kmh": 28.0,
        "weather_code": 63,
        "hourly": [
            ("09:00", 8.0, 85, "rain"),
            ("12:00", 9.0, 85, "rain"),
            ("15:00", 11.0, 75, "rain"),
            ("18:00", 9.0, 80, "rain"),
            ("21:00", 8.0, 70, "rain"),
            ("00:00", 7.0, 60, "cloudy"),
        ],
    },
    "chilly_morning": {
        "label": "Chladné ráno, teplé odpoledne",
        "description": "Ráno 4 °C, odpoledne 17 °C, aktuálně 10 °C",
        "temperature_c": 10.0,
        "apparent_temp_c": 9.0,
        "temp_min_c": 4.0,
        "temp_max_c": 17.0,
        "precipitation_prob": 15,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 11.0,
        "weather_code": 2,
        "hourly": [
            ("06:00", 4.0, 10, "fog"),
            ("09:00", 8.0, 15, "partly_cloudy"),
            ("12:00", 14.0, 15, "partly_cloudy"),
            ("15:00", 17.0, 10, "sun"),
            ("18:00", 13.0, 15, "partly_cloudy"),
            ("21:00", 8.0, 15, "partly_cloudy_night"),
        ],
    },
    "mild_spring": {
        "label": "Příjemné jaro",
        "description": "18 °C, polojasno, mírný vítr",
        "temperature_c": 18.0,
        "apparent_temp_c": 18.0,
        "temp_min_c": 12.0,
        "temp_max_c": 20.0,
        "precipitation_prob": 15,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 10.0,
        "weather_code": 2,
        "hourly": [
            ("09:00", 13.0, 10, "partly_cloudy"),
            ("12:00", 17.0, 15, "partly_cloudy"),
            ("15:00", 20.0, 15, "sun"),
            ("18:00", 18.0, 15, "partly_cloudy"),
            ("21:00", 14.0, 10, "partly_cloudy_night"),
            ("00:00", 12.0, 10, "cloudy"),
        ],
    },
    "hot_summer": {
        "label": "Letní vedro",
        "description": "29 °C, jasno, 5 % srážek",
        "temperature_c": 29.0,
        "apparent_temp_c": 31.0,
        "temp_min_c": 20.0,
        "temp_max_c": 31.0,
        "precipitation_prob": 5,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 8.0,
        "weather_code": 0,
        "hourly": [
            ("09:00", 23.0, 5, "sun"),
            ("12:00", 28.0, 5, "sun"),
            ("15:00", 31.0, 5, "sun"),
            ("18:00", 29.0, 10, "sun"),
            ("21:00", 24.0, 5, "partly_cloudy_night"),
            ("00:00", 20.0, 5, "moon"),
        ],
    },
}

_PRESET_ALIASES: dict[str, str] = {
    "chilly_morning_warm_afternoon": "chilly_morning",
}


def get_weather_presets() -> list[WeatherPreset]:
    """Return the 6 weather presets (live + 5 simulated weather scenarios)."""
    presets = [
        WeatherPreset(
            id="live",
            label="Aktuální počasí",
            description="Živá předpověď z Open-Meteo API pro zvolené město",
            temp_c=14.0,
            condition_icon="partly_cloudy",
        ),
    ]
    for preset_id in ("winter_snow", "rainy_autumn", "chilly_morning", "mild_spring", "hot_summer"):
        spec = _PRESET_SPECS[preset_id]
        _, icon = decode_wmo_weather(int(spec["weather_code"]))
        presets.append(
            WeatherPreset(
                id=preset_id,
                label=str(spec["label"]),
                description=str(spec["description"]),
                temp_c=float(spec["temperature_c"]),
                condition_icon=icon,
            )
        )
    return presets


def _build_city_display_name(name: str, admin1: str, country: str) -> str:
    parts = [name]
    if admin1 and _normalize_text(admin1) != _normalize_text(name):
        parts.append(admin1)
    if country and _normalize_text(country) != _normalize_text(name):
        parts.append(country)
    return ", ".join(parts)


def _search_fallback_cities(query: str) -> list[CityOption]:
    norm_q = _normalize_text(query)
    if not norm_q:
        return []
    seen: set[tuple[str, str]] = set()
    matches: list[CityOption] = []
    for key, opt in _FALLBACK_CITIES.items():
        if norm_q in key or norm_q in _normalize_text(opt.name):
            sig = (opt.name, opt.country)
            if sig not in seen:
                seen.add(sig)
                matches.append(opt)
    return matches[:6]


async def search_cities(query: str) -> list[CityOption]:
    """Search cities via Open-Meteo Geocoding API with 10-minute TTL cache."""
    clean_query = query.strip()
    if len(clean_query) < 2:
        return []

    cache_key = _normalize_text(clean_query)
    now = time.monotonic()
    cached = _geo_cache.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.get(
                GEOCODING_URL,
                params={
                    "name": clean_query,
                    "count": 6,
                    "language": "cs",
                    "format": "json",
                },
            )
            resp.raise_for_status()
            payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Open-Meteo Geocoding selhal pro '%s': %s (použit fallback)", clean_query, exc)
        return _search_fallback_cities(clean_query)

    results = payload.get("results") or []
    options: list[CityOption] = []
    for item in results:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        country = str(item.get("country") or item.get("country_code") or "").strip()
        admin1 = str(item.get("admin1") or "").strip()
        try:
            lat = float(item["latitude"])
            lon = float(item["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        options.append(
            CityOption(
                name=name,
                country=country,
                admin1=admin1,
                latitude=lat,
                longitude=lon,
                display_name=_build_city_display_name(name, admin1, country),
            )
        )

    if len(_geo_cache) > 256:
        _geo_cache.clear()
    _geo_cache[cache_key] = (now + CACHE_TTL_SECONDS, options)
    return options


def _build_hourly_point(
    raw_time: str,
    temp_val: float,
    prob_val: int,
    weather_code: int,
    is_day_val: Optional[int],
) -> WeatherHourlyPoint:
    hhmm = raw_time[11:16] if len(raw_time) >= 16 else raw_time
    hour = _parse_hour_from_time_str(raw_time)
    _, raw_icon = decode_wmo_weather(weather_code)
    icon = apply_day_night_icon(raw_icon, is_day=is_day_val, hour=hour)
    return WeatherHourlyPoint(
        time=hhmm,
        temp_c=round(float(temp_val), 1) + 0.0,
        precipitation_prob=max(0, min(100, int(round(prob_val)))),
        condition_icon=icon,
    )


def _extract_hourly_points_today(
    hourly_data: dict[str, Any],
    current_time_iso: Optional[str],
) -> tuple[list[WeatherHourlyPoint], int]:
    """Extract 6 clear 3-hour forecast slots starting near current local hour."""
    times: list[str] = hourly_data.get("time") or []
    temps: list[Any] = hourly_data.get("temperature_2m") or []
    probs: list[Any] = hourly_data.get("precipitation_probability") or []
    codes: list[Any] = hourly_data.get("weather_code") or []
    is_days: list[Any] = hourly_data.get("is_day") or []

    if not times or not temps:
        return ([], 0)

    start_idx = 0
    if current_time_iso:
        prefix = current_time_iso[:13]
        for idx, t_str in enumerate(times):
            if str(t_str).startswith(prefix):
                start_idx = idx
                break

    near_probs: list[int] = []
    for idx in range(start_idx, min(len(probs), start_idx + 6)):
        val = probs[idx]
        if val is not None:
            try:
                near_probs.append(int(round(float(val))))
            except (TypeError, ValueError):
                pass
    current_precip_prob = max(near_probs) if near_probs else 0

    points: list[WeatherHourlyPoint] = []
    for step in range(6):
        idx = start_idx + step * 3
        if idx >= len(times) or idx >= len(temps):
            break
        try:
            temp_val = float(temps[idx])
        except (TypeError, ValueError):
            continue
        try:
            prob_val = int(round(float(probs[idx]))) if idx < len(probs) and probs[idx] is not None else 0
        except (TypeError, ValueError):
            prob_val = 0
        try:
            w_code = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else 0
        except (TypeError, ValueError):
            w_code = 0
        is_day_val = is_days[idx] if idx < len(is_days) else None
        points.append(_build_hourly_point(str(times[idx]), temp_val, prob_val, w_code, is_day_val))

    return (points, max(0, min(100, current_precip_prob)))


def _extract_tomorrow_weather(
    hourly_data: dict[str, Any],
    daily_data: dict[str, Any],
) -> dict[str, Any]:
    """Extract tomorrow's daytime forecast summary and 6 daytime slots (06:00..21:00)."""
    times: list[str] = hourly_data.get("time") or []
    temps: list[Any] = hourly_data.get("temperature_2m") or []
    apparents: list[Any] = hourly_data.get("apparent_temperature") or []
    precips: list[Any] = hourly_data.get("precipitation") or []
    probs: list[Any] = hourly_data.get("precipitation_probability") or []
    codes: list[Any] = hourly_data.get("weather_code") or []
    winds: list[Any] = hourly_data.get("wind_speed_10m") or []
    is_days: list[Any] = hourly_data.get("is_day") or []

    daily_times: list[str] = daily_data.get("time") or []
    daily_mins = daily_data.get("temperature_2m_min") or []
    daily_maxs = daily_data.get("temperature_2m_max") or []
    daily_probs = daily_data.get("precipitation_probability_max") or []
    daily_precip_sums = daily_data.get("precipitation_sum") or []
    daily_codes = daily_data.get("weather_code") or []
    daily_winds = daily_data.get("wind_speed_10m_max") or []

    # Locate tomorrow's 24-hour slice in hourly array
    tomorrow_start = 24 if len(times) >= 48 else max(0, len(times) - 24)
    if len(daily_times) >= 2 and daily_times[1]:
        tomorrow_date = str(daily_times[1])[:10]
        for idx, t_str in enumerate(times):
            if str(t_str).startswith(tomorrow_date):
                tomorrow_start = idx
                break

    tomorrow_end = min(len(times), tomorrow_start + 24)
    target_hours = (6, 9, 12, 15, 18, 21)
    hourly_points: list[WeatherHourlyPoint] = []
    midday_idx = min(tomorrow_start + 12, len(times) - 1) if times else 0

    for h in target_hours:
        idx = tomorrow_start + h
        if idx >= tomorrow_end or idx >= len(temps):
            continue
        try:
            t_val = float(temps[idx])
        except (TypeError, ValueError):
            continue
        p_val = int(round(float(probs[idx]))) if idx < len(probs) and probs[idx] is not None else 0
        c_val = int(codes[idx]) if idx < len(codes) and codes[idx] is not None else 0
        d_val = is_days[idx] if idx < len(is_days) else None
        hourly_points.append(_build_hourly_point(str(times[idx]), t_val, p_val, c_val, d_val))

    # Daytime temperature (12:00) and apparent temperature
    day_temps = [
        float(temps[i])
        for i in range(tomorrow_start, min(tomorrow_end, len(temps)))
        if temps[i] is not None
    ]
    temp_min_c = (
        round(float(daily_mins[1]), 1)
        if len(daily_mins) >= 2 and daily_mins[1] is not None
        else (round(min(day_temps), 1) if day_temps else 10.0)
    )
    temp_max_c = (
        round(float(daily_maxs[1]), 1)
        if len(daily_maxs) >= 2 and daily_maxs[1] is not None
        else (round(max(day_temps), 1) if day_temps else 16.0)
    )

    if midday_idx < len(temps) and temps[midday_idx] is not None:
        temp_c = round(float(temps[midday_idx]), 1)
    else:
        temp_c = round((temp_min_c + temp_max_c) / 2.0, 1)

    if midday_idx < len(apparents) and apparents[midday_idx] is not None:
        apparent_c = round(float(apparents[midday_idx]), 1)
    else:
        apparent_c = temp_c

    # Max precipitation probability & total precipitation
    day_probs = [
        int(round(float(probs[i])))
        for i in range(tomorrow_start, min(tomorrow_end, len(probs)))
        if probs[i] is not None
    ]
    if len(daily_probs) >= 2 and daily_probs[1] is not None:
        precip_prob = int(round(float(daily_probs[1])))
    elif day_probs:
        precip_prob = max(day_probs)
    else:
        precip_prob = 0
    precip_prob = max(0, min(100, precip_prob))

    if len(daily_precip_sums) >= 2 and daily_precip_sums[1] is not None:
        precip_mm = round(float(daily_precip_sums[1]), 2)
    else:
        day_precs = [
            float(precips[i])
            for i in range(tomorrow_start, min(tomorrow_end, len(precips)))
            if precips[i] is not None
        ]
        precip_mm = round(sum(day_precs), 2) if day_precs else 0.0

    # Max daytime wind
    if len(daily_winds) >= 2 and daily_winds[1] is not None:
        wind_kmh = round(float(daily_winds[1]), 1)
    else:
        day_winds = [
            float(winds[i])
            for i in range(tomorrow_start + 6, min(tomorrow_end, len(winds)))
            if winds[i] is not None
        ]
        wind_kmh = round(max(day_winds), 1) if day_winds else 12.0

    # Weather code (daily summary or midday code)
    if len(daily_codes) >= 2 and daily_codes[1] is not None:
        weather_code = int(daily_codes[1])
    elif midday_idx < len(codes) and codes[midday_idx] is not None:
        weather_code = int(codes[midday_idx])
    else:
        weather_code = 2

    condition_label, condition_icon = decode_wmo_weather(weather_code)

    return {
        "temperature_c": temp_c,
        "apparent_temp_c": apparent_c,
        "temp_min_c": temp_min_c,
        "temp_max_c": temp_max_c,
        "precipitation_prob": precip_prob,
        "precipitation_mm": precip_mm,
        "wind_speed_kmh": wind_kmh,
        "weather_code": weather_code,
        "condition_label": condition_label,
        "condition_icon": condition_icon,
        "hourly": hourly_points,
    }


def _build_simulated_weather(
    preset_id: str,
    city: str,
    lat: Optional[float],
    lon: Optional[float],
) -> WeatherReport:
    canonical_id = _PRESET_ALIASES.get(preset_id, preset_id)
    spec = _PRESET_SPECS.get(canonical_id)
    if spec is None:
        raise InvalidPresetError(preset_id)

    clean_city = (city or DEFAULT_CITY).strip() or DEFAULT_CITY
    fallback_opt = _FALLBACK_CITIES.get(_normalize_text(clean_city))
    resolved_city = fallback_opt.name if fallback_opt else clean_city
    resolved_country = fallback_opt.country if fallback_opt else "Simulace"
    resolved_lat = lat if lat is not None else (fallback_opt.latitude if fallback_opt else 50.0755)
    resolved_lon = lon if lon is not None else (fallback_opt.longitude if fallback_opt else 14.4378)

    temp_c = float(spec["temperature_c"])
    app_c = float(spec["apparent_temp_c"])
    min_c = float(spec["temp_min_c"])
    max_c = float(spec["temp_max_c"])
    precip_prob = int(spec["precipitation_prob"])
    precip_mm = float(spec["precipitation_mm"])
    wind_kmh = float(spec["wind_speed_kmh"])
    w_code = int(spec["weather_code"])
    label, icon = decode_wmo_weather(w_code)

    hourly = [
        WeatherHourlyPoint(
            time=t,
            temp_c=float(temp),
            precipitation_prob=int(prob),
            condition_icon=apply_day_night_icon(ic, hour=_parse_hour_from_time_str(t)),
        )
        for (t, temp, prob, ic) in spec["hourly"]
    ]

    advice = build_layering_advice(
        temperature_c=temp_c,
        apparent_temp_c=app_c,
        temp_min_c=min_c,
        temp_max_c=max_c,
        precipitation_prob=precip_prob,
        wind_speed_kmh=wind_kmh,
        condition_icon=icon,
        precipitation_mm=precip_mm,
        day_offset=0,
    )

    return WeatherReport(
        city=resolved_city,
        country=resolved_country,
        latitude=resolved_lat,
        longitude=resolved_lon,
        is_simulated=True,
        preset_id=canonical_id,
        day_offset=0,
        day_label="Simulace",
        temperature_c=temp_c,
        apparent_temp_c=app_c,
        temp_min_c=min_c,
        temp_max_c=max_c,
        precipitation_prob=precip_prob,
        precipitation_mm=precip_mm,
        wind_speed_kmh=wind_kmh,
        weather_code=w_code,
        condition_label=label,
        condition_icon=icon,
        layering_advice=advice,
        hourly=hourly,
        fetched_at=datetime.now(timezone.utc),
    )


def _build_offline_fallback_weather(
    city: str,
    country: str,
    lat: float,
    lon: float,
    day_offset: int = 0,
) -> WeatherReport:
    """Graceful fallback weather report when Open-Meteo Forecast API cannot be reached."""
    temp_c = 13.0 if day_offset == 0 else 14.0
    app_c = 11.5 if day_offset == 0 else 12.5
    min_c = 8.0
    max_c = 16.0
    precip_prob = 25
    wind_kmh = 14.0
    w_code = 2
    label, icon = decode_wmo_weather(w_code)
    day_label = "Zítra" if day_offset == 1 else "Dnes"

    advice = (
        build_layering_advice(
            temp_c,
            app_c,
            min_c,
            max_c,
            precip_prob,
            wind_kmh,
            icon,
            day_offset=day_offset,
        )
        + " (Pozn.: Živá meteorologická služba je dočasně nedostupná, zobrazen záložní odhad.)"
    )
    slots = [
        ("06:00", 8.0, 20, "partly_cloudy"),
        ("09:00", 10.0, 20, "partly_cloudy"),
        ("12:00", temp_c, 25, "partly_cloudy"),
        ("15:00", max_c, 20, "partly_cloudy"),
        ("18:00", 13.0, 25, "cloudy"),
        ("21:00", 10.0, 20, "partly_cloudy"),
    ]
    return WeatherReport(
        city=city,
        country=country,
        latitude=lat,
        longitude=lon,
        is_simulated=False,
        preset_id=None,
        day_offset=day_offset,
        day_label=day_label,
        temperature_c=temp_c,
        apparent_temp_c=app_c,
        temp_min_c=min_c,
        temp_max_c=max_c,
        precipitation_prob=precip_prob,
        precipitation_mm=0.0,
        wind_speed_kmh=wind_kmh,
        weather_code=w_code,
        condition_label=label,
        condition_icon=icon,
        layering_advice=advice,
        hourly=[
            WeatherHourlyPoint(
                time=t,
                temp_c=tc,
                precipitation_prob=pp,
                condition_icon=apply_day_night_icon(ic, hour=_parse_hour_from_time_str(t)),
            )
            for (t, tc, pp, ic) in slots
        ],
        fetched_at=datetime.now(timezone.utc),
    )


async def get_weather(
    city: str = DEFAULT_CITY,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    preset: Optional[str] = None,
    day_offset: int = 0,
) -> WeatherReport:
    """Fetch live weather from Open-Meteo API (today/tomorrow) or return a simulated scenario."""
    clean_preset = (preset or "").strip().lower()
    if clean_preset and clean_preset != "live":
        return _build_simulated_weather(clean_preset, city=city, lat=lat, lon=lon)

    day_idx = 1 if int(day_offset) == 1 else 0
    day_label = "Zítra" if day_idx == 1 else "Dnes"

    resolved_city = (city or DEFAULT_CITY).strip() or DEFAULT_CITY
    resolved_country = ""

    if lat is None or lon is None:
        candidates = await search_cities(resolved_city)
        if not candidates:
            raise CityNotFoundError(resolved_city)
        best = candidates[0]
        resolved_city = best.name
        resolved_country = best.country
        lat = best.latitude
        lon = best.longitude
    else:
        fallback_opt = _FALLBACK_CITIES.get(_normalize_text(resolved_city))
        if fallback_opt:
            resolved_country = fallback_opt.country

    cache_key = f"{lat:.2f}:{lon:.2f}:{_normalize_text(resolved_city)}:d{day_idx}"
    now = time.monotonic()
    cached = _forecast_cache.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.get(
                FORECAST_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,is_day",
                    "hourly": "temperature_2m,apparent_temperature,precipitation,precipitation_probability,weather_code,wind_speed_10m,is_day",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code,wind_speed_10m_max",
                    "timezone": "auto",
                    "forecast_days": 2,
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(
            "Open-Meteo Forecast selhal pro %s (%.3f, %.3f): %s (použit záložní odhad)",
            resolved_city,
            lat,
            lon,
            exc,
        )
        return _build_offline_fallback_weather(
            resolved_city,
            resolved_country,
            lat,
            lon,
            day_offset=day_idx,
        )

    current = data.get("current") or {}
    hourly_raw = data.get("hourly") or {}
    daily_raw = data.get("daily") or {}

    if day_idx == 1:
        parsed = _extract_tomorrow_weather(hourly_raw, daily_raw)
        temp_c = parsed["temperature_c"]
        apparent_c = parsed["apparent_temp_c"]
        temp_min_c = parsed["temp_min_c"]
        temp_max_c = parsed["temp_max_c"]
        precip_prob = parsed["precipitation_prob"]
        precip_mm = parsed["precipitation_mm"]
        wind_kmh = parsed["wind_speed_kmh"]
        weather_code = parsed["weather_code"]
        condition_label = parsed["condition_label"]
        condition_icon = parsed["condition_icon"]
        hourly_points = parsed["hourly"]
    else:
        temp_c = round(float(current.get("temperature_2m", 12.0)), 1)
        apparent_c = round(float(current.get("apparent_temperature", temp_c)), 1)
        precip_mm = round(float(current.get("precipitation", 0.0)), 2)
        wind_kmh = round(float(current.get("wind_speed_10m", 0.0)), 1)
        weather_code = int(current.get("weather_code", 0))
        condition_label, raw_icon = decode_wmo_weather(weather_code)

        current_hour = _parse_hour_from_time_str(str(current.get("time") or ""))
        current_is_day = current.get("is_day")
        condition_icon = apply_day_night_icon(raw_icon, is_day=current_is_day, hour=current_hour)

        daily_mins = daily_raw.get("temperature_2m_min") or []
        daily_maxs = daily_raw.get("temperature_2m_max") or []
        daily_precip_probs = daily_raw.get("precipitation_probability_max") or []

        temp_min_c = (
            round(float(daily_mins[0]), 1)
            if daily_mins and daily_mins[0] is not None
            else round(temp_c - 3.0, 1)
        )
        temp_max_c = (
            round(float(daily_maxs[0]), 1)
            if daily_maxs and daily_maxs[0] is not None
            else round(temp_c + 3.0, 1)
        )

        hourly_points, near_precip_prob = _extract_hourly_points_today(hourly_raw, current.get("time"))
        daily_prob = (
            int(round(float(daily_precip_probs[0])))
            if daily_precip_probs and daily_precip_probs[0] is not None
            else 0
        )
        precip_prob = max(near_precip_prob, daily_prob if precip_mm > 0.1 else 0)
        if precip_mm >= 0.3:
            precip_prob = max(precip_prob, 75)
        elif precip_prob == 0 and daily_prob > 0:
            precip_prob = daily_prob
        precip_prob = max(0, min(100, precip_prob))

    advice = build_layering_advice(
        temperature_c=temp_c,
        apparent_temp_c=apparent_c,
        temp_min_c=temp_min_c,
        temp_max_c=temp_max_c,
        precipitation_prob=precip_prob,
        wind_speed_kmh=wind_kmh,
        condition_icon=condition_icon,
        precipitation_mm=precip_mm,
        day_offset=day_idx,
    )

    report = WeatherReport(
        city=resolved_city,
        country=resolved_country,
        latitude=round(lat, 4),
        longitude=round(lon, 4),
        is_simulated=False,
        preset_id=None,
        day_offset=day_idx,
        day_label=day_label,
        temperature_c=temp_c,
        apparent_temp_c=apparent_c,
        temp_min_c=temp_min_c,
        temp_max_c=temp_max_c,
        precipitation_prob=precip_prob,
        precipitation_mm=precip_mm,
        wind_speed_kmh=wind_kmh,
        weather_code=weather_code,
        condition_label=condition_label,
        condition_icon=condition_icon,
        layering_advice=advice,
        hourly=hourly_points,
        fetched_at=datetime.now(timezone.utc),
    )

    if len(_forecast_cache) > 256:
        _forecast_cache.clear()
    _forecast_cache[cache_key] = (now + CACHE_TTL_SECONDS, report)
    return report
