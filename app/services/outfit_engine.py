from __future__ import annotations

import hashlib
import itertools
import random
from dataclasses import dataclass
from typing import Optional

from app.config import OCCASION_LABELS_CS
from app.schemas import (
    GarmentRead,
    OccasionKey,
    OutfitRecommendResponse,
    OutfitSuggestion,
    WeatherReport,
)


@dataclass(frozen=True)
class WeatherContext:
    temp_c: float
    apparent_c: float
    eff_temp: float
    temp_min_c: float
    temp_max_c: float
    temp_swing: float
    precip_prob: int
    wind_kmh: float
    condition_icon: str
    condition_label: str
    regime: str  # "freezing" | "cool" | "mild" | "hot"
    is_rainy: bool
    is_heavy_rain: bool
    is_snowy: bool
    is_windy: bool
    has_big_swing: bool
    outerwear_need: str  # "required" | "optional" | "avoid"


@dataclass(frozen=True)
class GarmentTraits:
    is_tank_or_crop: bool
    is_tank: bool
    is_crop: bool
    is_sweater_or_hoodie: bool
    is_sweater: bool
    is_long_sleeve: bool
    is_tshirt_or_polo: bool
    is_sweatpants: bool
    is_leggings: bool
    is_jeans: bool
    is_baggy: bool
    is_flared: bool
    is_linen_or_light_trousers: bool
    is_shorts_or_skirt: bool
    is_light_colored: bool
    is_dark_colored: bool
    is_winter_coat: bool
    is_leather_jacket: bool
    is_bomber: bool
    is_leather_or_bomber: bool
    is_burgundy_or_red: bool
    is_olive_or_green: bool
    is_graphic_or_raglan: bool
    luminance: float


def _hex_luminance(hex_color: str) -> float:
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        return 128.0
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
    except ValueError:
        return 128.0
    return 0.299 * r + 0.587 * g + 0.114 * b


def _extract_traits(g: GarmentRead) -> GarmentTraits:
    text = f"{g.name} {g.subcategory} {g.notes}".lower()
    color_text = (g.color_name or "").lower()
    lum = _hex_luminance(g.color_hex)

    is_crop = g.category == "top" and ("crop" in text)
    is_tank = g.category == "top" and any(
        k in text for k in ("tílko", "tilko", "halter", "bez rukáv", "bez rukav", "ramínk", "ramink", "tank")
    )
    is_tank_or_crop = g.category == "top" and (is_crop or is_tank or g.warmth_level <= 1)

    is_sweater = g.category == "top" and any(
        k in text for k in ("svetr", "kardigan", "cardigan", "rolák", "rolak", "pleten", "knit")
    )
    is_sweater_or_hoodie = g.category == "top" and (
        is_sweater
        or any(k in text for k in ("mikina", "hoodie"))
        or g.warmth_level >= 4
    )
    is_long_sleeve = g.category == "top" and (
        any(k in text for k in ("dlouhým rukáv", "dlouhym rukav", "dlouhý rukáv", "long sleeve", "raglan", "raglán", "košile", "kosile"))
        or (g.warmth_level == 3 and not is_sweater_or_hoodie and not is_tank_or_crop)
    )
    is_tshirt_or_polo = g.category == "top" and (
        any(k in text for k in ("tričko", "tricko", "polo", "t-shirt"))
        and not is_long_sleeve
        and not is_tank_or_crop
    )

    is_sweatpants = g.category == "bottom" and any(
        k in text for k in ("teplák", "teplak", "jogger", "sweatpant")
    )
    is_leggings = g.category == "bottom" and any(
        k in text for k in ("legín", "legin", "legging")
    )
    is_jeans = g.category == "bottom" and any(
        k in text for k in ("džín", "dzin", "denim", "jean")
    )
    is_baggy = any(
        k in text for k in ("baggy", "širok", "sirok", "wide", "cargo", "oversize", "voln")
    )
    is_flared = any(k in text for k in ("zvon", "flared", "flare"))
    is_shorts_or_skirt = g.category == "bottom" and any(
        k in text for k in ("kraťas", "kratas", "šortk", "sortk", "sukn", "shorts", "skirt")
    )
    is_linen_or_light_trousers = g.category == "bottom" and (
        any(k in text for k in ("plátěn", "platen", "lněn", "lnen", "linen", "letní kalhot", "letni kalhot"))
        or (g.warmth_level <= 2 and not is_leggings and not is_shorts_or_skirt and not is_jeans)
    )

    is_light_colored = (
        any(k in color_text for k in ("bíl", "bil", "krém", "krem", "smetan", "slonov", "světl", "svetl", "béž", "bez"))
        or lum >= 205.0
    )
    is_dark_colored = (
        any(k in color_text for k in ("čern", "cern", "tmav", "antracit", "uhlov", "vínov", "vinov", "navy"))
        or lum <= 78.0
    )

    is_winter_coat = g.category == "outerwear" and (
        g.warmth_level >= 5
        or any(k in text for k in ("zimní", "zimni", "kožíš", "kozis", "péřov", "perov", "puffer", "parka", "zateplen"))
    )
    is_leather_jacket = g.category == "outerwear" and any(
        k in text for k in ("kožen", "kozen", "křivák", "krivak", "leather")
    )
    is_bomber = g.category == "outerwear" and ("bomber" in text)
    is_leather_or_bomber = is_leather_jacket or is_bomber
    is_burgundy_or_red = g.color_family == "red" or any(
        k in color_text for k in ("vínov", "vinov", "bordó", "bordo", "červen", "cerven")
    )
    is_olive_or_green = g.color_family == "green" or any(
        k in color_text for k in ("oliv", "zelen", "khaki")
    )
    is_graphic_or_raglan = any(
        k in text for k in ("grafic", "potisk", "raglan", "raglán", "print", "logo")
    )

    return GarmentTraits(
        is_tank_or_crop=is_tank_or_crop,
        is_tank=is_tank,
        is_crop=is_crop,
        is_sweater_or_hoodie=is_sweater_or_hoodie,
        is_sweater=is_sweater,
        is_long_sleeve=is_long_sleeve,
        is_tshirt_or_polo=is_tshirt_or_polo,
        is_sweatpants=is_sweatpants,
        is_leggings=is_leggings,
        is_jeans=is_jeans,
        is_baggy=is_baggy,
        is_flared=is_flared,
        is_linen_or_light_trousers=is_linen_or_light_trousers,
        is_shorts_or_skirt=is_shorts_or_skirt,
        is_light_colored=is_light_colored,
        is_dark_colored=is_dark_colored,
        is_winter_coat=is_winter_coat,
        is_leather_jacket=is_leather_jacket,
        is_bomber=is_bomber,
        is_leather_or_bomber=is_leather_or_bomber,
        is_burgundy_or_red=is_burgundy_or_red,
        is_olive_or_green=is_olive_or_green,
        is_graphic_or_raglan=is_graphic_or_raglan,
        luminance=lum,
    )


def _build_weather_context(weather: WeatherReport, occasion: OccasionKey) -> WeatherContext:
    eff_temp = min(weather.temperature_c, weather.apparent_temp_c)
    swing = max(0.0, weather.temp_max_c - weather.temp_min_c)
    is_snowy = weather.condition_icon == "snow" or (eff_temp <= 1.0 and weather.precipitation_prob >= 45)
    is_rainy = (
        not is_snowy
        and (
            weather.precipitation_prob >= 45
            or weather.precipitation_mm >= 0.4
            or weather.condition_icon in {"rain", "storm"}
        )
    )
    is_heavy_rain = (
        not is_snowy
        and (
            weather.precipitation_prob >= 50
            or weather.precipitation_mm >= 1.0
            or weather.condition_icon in {"rain", "storm"}
        )
    )
    is_windy = weather.wind_speed_kmh >= 20.0
    has_big_swing = swing >= 8.0 and weather.temp_min_c <= 11.0 and weather.temp_max_c >= 15.0

    if is_snowy or weather.temperature_c < 5.0 or (eff_temp < 5.0 and not is_rainy):
        regime = "freezing"
    elif eff_temp < 15.0:
        regime = "cool"
    elif eff_temp < 23.0 and weather.temperature_c < 24.0:
        regime = "mild"
    else:
        regime = "hot"

    if regime == "freezing":
        outerwear_need = "required"
    elif regime == "cool":
        outerwear_need = (
            "required"
            if (eff_temp < 13.0 or is_rainy or is_windy or has_big_swing)
            else "optional"
        )
    elif regime == "mild":
        if (
            has_big_swing
            or weather.temp_min_c < 12.0
            or is_rainy
            or is_windy
            or eff_temp < 17.5
            or (occasion == "evening" and eff_temp <= 21.0)
        ):
            outerwear_need = "optional"
        else:
            outerwear_need = "avoid"
    else:
        outerwear_need = "avoid"

    return WeatherContext(
        temp_c=weather.temperature_c,
        apparent_c=weather.apparent_temp_c,
        eff_temp=eff_temp,
        temp_min_c=weather.temp_min_c,
        temp_max_c=weather.temp_max_c,
        temp_swing=swing,
        precip_prob=weather.precipitation_prob,
        wind_kmh=weather.wind_speed_kmh,
        condition_icon=weather.condition_icon,
        condition_label=weather.condition_label,
        regime=regime,
        is_rainy=is_rainy,
        is_heavy_rain=is_heavy_rain,
        is_snowy=is_snowy,
        is_windy=is_windy,
        has_big_swing=has_big_swing,
        outerwear_need=outerwear_need,
    )


def _clamp_score(val: float, cap: float = 98.0) -> int:
    return max(0, min(int(round(cap)), int(round(val))))


def _sort_layers(items: list[GarmentRead]) -> list[GarmentRead]:
    priority = {
        "outerwear": 0,
        "dress": 1,
        "top": 2,
        "bottom": 3,
        "shoes": 4,
        "accessory": 5,
    }
    return sorted(
        items,
        key=lambda g: (
            priority.get(g.category, 9),
            -g.warmth_level if g.category == "top" else g.warmth_level,
            g.id,
        ),
    )


def _score_weather_fit(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
    wx: WeatherContext,
    occasion: OccasionKey,
) -> int:
    score = 52.0
    cap = 97.0

    outerwears = [g for g in items if g.category == "outerwear"]
    tops = [g for g in items if g.category == "top"]
    bottoms = [g for g in items if g.category == "bottom"]
    dresses = [g for g in items if g.category == "dress"]
    all_tags = {tag for g in items for tag in g.weather_tags}

    max_outer_w = max((g.warmth_level for g in outerwears), default=0)
    max_top_w = max((g.warmth_level for g in tops), default=0)
    has_sweater_layer = any(traits_map[g.id].is_sweater_or_hoodie for g in tops)
    has_rain_ok_outer = any("rain_ok" in g.weather_tags for g in outerwears)

    if wx.regime == "freezing":
        # Outerwear is essential in freezing conditions (< 5 °C / snow)
        if not outerwears:
            score -= 48.0
            cap = min(cap, 45.0)
        elif max_outer_w >= 5:
            score += 20.0
        elif max_outer_w == 4:
            score += 9.0 if wx.eff_temp >= 2.0 else 3.0
            if wx.eff_temp <= 2.0:
                cap = min(cap, 82.0)
        else:
            score -= 16.0
            cap = min(cap, 68.0)

        # Warm top layer strongly preferred; short sleeves penalized, tank/crop heavily penalized
        if tops:
            if has_sweater_layer or max_top_w >= 4:
                score += 18.0
            elif max_top_w == 3:
                score += 12.0
            elif max_top_w == 2:
                score -= 18.0
                if wx.eff_temp <= 2.0:
                    cap = min(cap, 74.0)
                else:
                    cap = min(cap, 80.0)
            else:
                score -= 40.0
                if not has_sweater_layer:
                    cap = min(cap, 52.0)

            if any(traits_map[g.id].is_tank_or_crop for g in tops) and not has_sweater_layer:
                score -= 22.0
                cap = min(cap, 52.0)
        elif dresses:
            dress_w = max(g.warmth_level for g in dresses)
            if dress_w >= 4:
                score += 4.0
            else:
                score -= 24.0
                cap = min(cap, 66.0)

        # Sturdy warm trousers; penalize linen/white trousers and shorts in snow/frost/rain
        for b in bottoms:
            bt = traits_map[b.id]
            if bt.is_shorts_or_skirt:
                score -= 44.0
                cap = min(cap, 46.0)
            elif bt.is_linen_or_light_trousers:
                score -= 32.0
                cap = min(cap, 62.0)
            elif bt.is_light_colored and (wx.is_snowy or wx.is_rainy):
                score -= 22.0
                cap = min(cap, 74.0)
            elif bt.is_jeans or b.warmth_level >= 3:
                score += 7.0
                if bt.is_dark_colored and (wx.is_snowy or wx.is_rainy):
                    score += 3.0
            elif bt.is_leggings:
                score -= 10.0

        if "wind_ok" in all_tags and wx.is_windy:
            score += 3.0
        if (wx.is_snowy or wx.is_heavy_rain) and outerwears:
            if has_rain_ok_outer:
                score += 4.0
            else:
                score -= 12.0
                cap = min(cap, 80.0)

    elif wx.regime == "cool":
        # 5–15 °C (including rainy autumn & chilly morning 4->17 °C)
        cold_wet = wx.is_rainy and wx.eff_temp <= 10.0

        if wx.has_big_swing and not wx.is_rainy:
            # Removable transitional jacket + layerable base top is ideal
            if outerwears:
                if max_outer_w in (3, 4):
                    score += 20.0
                elif max_outer_w == 5:
                    score += 4.0  # A bit warm for afternoon
                    cap = min(cap, 85.0)
                else:
                    score += 10.0
            else:
                score -= 22.0
                cap = min(cap, 72.0)

            if tops:
                has_tank_crop = any(traits_map[g.id].is_tank_or_crop for g in tops)
                if has_tank_crop:
                    # Evening tank under leather jacket in dry 9–15 °C is acceptable for a date
                    if occasion == "evening" and outerwears and any(traits_map[g.id].is_tank for g in tops):
                        score += 4.0
                        cap = min(cap, 86.0)
                    else:
                        score -= 24.0
                        cap = min(cap, 68.0)
                elif max_top_w == 3 or (max_top_w == 2 and any("layerable" in g.weather_tags for g in tops)):
                    score += 16.0
                elif max_top_w == 2:
                    score += 11.0
                elif max_top_w >= 4:
                    score += 4.0 if max_outer_w <= 4 else -10.0
        else:
            if outerwears:
                if max_outer_w in (3, 4):
                    score += 18.0
                elif max_outer_w == 5:
                    score += 13.0 if wx.eff_temp <= 8.0 else 6.0
                else:
                    score += 8.0
            else:
                if wx.eff_temp < 13.0 or wx.is_rainy or wx.is_windy:
                    score -= 30.0
                    cap = min(cap, 62.0)
                elif has_sweater_layer:
                    score += 8.0
                else:
                    score -= 14.0
                    cap = min(cap, 75.0)

            if tops:
                has_tank_crop = any(traits_map[g.id].is_tank_or_crop for g in tops)
                if cold_wet:
                    # Cold & rainy (<= 10 °C effective, >= 45% precip): short sleeves & sleeveless clearly penalized!
                    if has_tank_crop:
                        score -= 40.0
                        cap = min(cap, 55.0)
                    elif max_top_w >= 4:
                        score += 17.0
                    elif max_top_w == 3:
                        score += 14.0
                    else:
                        # Short-sleeve polo / t-shirt in 6 °C apparent rain: NEVER 99-100%, max ~78%
                        score -= 16.0
                        cap = min(cap, 78.0)
                else:
                    if has_tank_crop:
                        if occasion == "evening" and outerwears and not wx.is_rainy and wx.eff_temp >= 8.0 and any(traits_map[g.id].is_tank for g in tops):
                            score += 4.0
                            cap = min(cap, 86.0)
                        else:
                            score -= 34.0
                            cap = min(cap, 62.0)
                    elif max_top_w in (3, 4):
                        score += 14.0
                    elif max_top_w == 2:
                        score += 6.0 if wx.eff_temp >= 10.0 else -6.0
                        if wx.eff_temp < 9.0:
                            cap = min(cap, 82.0)

        # Rain & wind adjustments
        if wx.is_rainy:
            if outerwears:
                if has_rain_ok_outer:
                    score += 11.0
                else:
                    # Outerwear WITHOUT rain_ok must be penalized in heavy rain — NEVER 100%!
                    score -= 14.0
                    if wx.is_heavy_rain:
                        cap = min(cap, 78.0)
                    else:
                        cap = min(cap, 84.0)

            for b in bottoms:
                bt = traits_map[b.id]
                if bt.is_shorts_or_skirt:
                    score -= 36.0
                    cap = min(cap, 52.0)
                elif bt.is_linen_or_light_trousers or (bt.is_light_colored and bt.is_baggy):
                    score -= 40.0
                    cap = min(cap, 60.0)
                elif bt.is_light_colored:
                    score -= 22.0
                    cap = min(cap, 74.0)
                elif bt.is_dark_colored or "rain_ok" in b.weather_tags:
                    score += 7.0
                elif bt.is_jeans:
                    score += 4.0
        else:
            for b in bottoms:
                bt = traits_map[b.id]
                if bt.is_shorts_or_skirt:
                    score -= 24.0
                    cap = min(cap, 64.0)
                elif bt.is_jeans or b.warmth_level >= 3:
                    score += 7.0
                elif bt.is_linen_or_light_trousers:
                    score += 2.0 if wx.temp_max_c >= 16.0 else -10.0

        if wx.is_windy and "wind_ok" in all_tags:
            score += 4.0

    elif wx.regime == "mild":
        # 15–22 °C
        if outerwears:
            if max_outer_w >= 5:
                score -= 46.0  # Never wear heavy winter parka at 18 °C
                cap = min(cap, 52.0)
            elif max_outer_w == 4:
                if occasion == "evening" and wx.eff_temp <= 21.0:
                    score += 18.0  # Evenings cool down after sunset — leather jacket/blazer is ideal
                elif (
                    wx.has_big_swing
                    or wx.temp_min_c < 12.0
                    or wx.is_rainy
                    or wx.eff_temp < 17.0
                ):
                    score += 14.0
                elif wx.eff_temp <= 18.5:
                    score += 2.0
                    cap = min(cap, 85.0)
                else:
                    score -= 18.0
                    cap = min(cap, 72.0)
            else:
                score += 15.0 if (wx.temp_min_c < 13.0 or wx.is_rainy or occasion == "evening") else 6.0
        else:
            if occasion == "evening" and wx.temp_min_c < 15.0:
                score += 10.0  # Still wearable indoors, but a light evening jacket is better outside
            elif wx.eff_temp >= 17.5 and not wx.is_rainy:
                score += 17.0
            elif has_sweater_layer or max_top_w == 3:
                score += 14.0
            else:
                score += 6.0

        if tops:
            if not outerwears:
                if wx.eff_temp >= 18.0:
                    if max_top_w in (2, 3):
                        score += 15.0
                    elif max_top_w == 4:
                        score += 4.0 if wx.eff_temp <= 18.5 else -14.0
                        if wx.eff_temp >= 20.0:
                            cap = min(cap, 74.0)
                    elif max_top_w == 1:
                        score += 8.0 if wx.eff_temp >= 19.5 else -6.0
                else:
                    if max_top_w in (3, 4):
                        score += 15.0
                    elif max_top_w == 2:
                        score += 4.0
                    else:
                        score -= 18.0
            else:
                if max_top_w in (1, 2):
                    score += 13.0
                elif max_top_w == 3:
                    score += 7.0
                elif max_top_w >= 4:
                    score -= 14.0
                    cap = min(cap, 76.0)

        for b in bottoms:
            bt = traits_map[b.id]
            if bt.is_jeans or bt.is_linen_or_light_trousers or b.warmth_level in (2, 3):
                score += 8.0
            if wx.is_rainy and (bt.is_linen_or_light_trousers or bt.is_light_colored):
                score -= 22.0
                cap = min(cap, 72.0)

    else:
        # Hot summer >= 23–24 °C
        if outerwears:
            # Only present if user explicitly locked a jacket in summer heat!
            if max_outer_w >= 4:
                score -= 52.0
                cap = min(cap, 42.0)
            else:
                score -= 32.0
                cap = min(cap, 55.0)
        else:
            score += 12.0

        if tops:
            if max_top_w <= 1:
                score += 20.0
            elif max_top_w == 2:
                score += 16.0
            elif max_top_w == 3:
                score -= 22.0
                cap = min(cap, 68.0)
            else:
                score -= 50.0
                cap = min(cap, 45.0)
            if any("breathable" in g.weather_tags for g in tops):
                score += 4.0
        elif dresses:
            dress_w = max(g.warmth_level for g in dresses)
            if dress_w <= 2:
                score += 20.0
            else:
                score -= 20.0
                cap = min(cap, 70.0)

        for b in bottoms:
            bt = traits_map[b.id]
            if bt.is_shorts_or_skirt or bt.is_linen_or_light_trousers or b.warmth_level <= 2:
                score += 16.0
                if bt.is_light_colored:
                    score += 3.0
            elif bt.is_jeans:
                if bt.is_light_colored:
                    score += 1.0
                    cap = min(cap, 81.0)
                else:
                    score -= 12.0
                    cap = min(cap, 73.0)
            elif bt.is_sweatpants:
                score -= 26.0
                cap = min(cap, 62.0)
            elif bt.is_dark_colored and b.warmth_level >= 3:
                score -= 18.0
                cap = min(cap, 70.0)

        if "breathable" in all_tags:
            score += 3.0

    # Seasonal tag alignment
    target_seasons = {
        "freezing": {"winter", "all_season"},
        "cool": {"spring_autumn", "all_season", "winter"},
        "mild": {"spring_autumn", "all_season", "summer"},
        "hot": {"summer", "all_season"},
    }[wx.regime]
    for g in items:
        if g.season in target_seasons:
            score += 1.5
        elif wx.regime == "hot" and g.season == "winter":
            score -= 14.0
        elif wx.regime == "freezing" and g.season == "summer":
            score -= 10.0

    return _clamp_score(score, cap=cap)


def _score_color_harmony(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
) -> int:
    if len(items) <= 1:
        return 84

    families = [g.color_family for g in items]
    non_neutrals = [f for f in families if f != "neutral"]
    unique_non_neutral = set(non_neutrals)

    score = 84.0

    if not unique_non_neutral:
        lums = [traits_map[g.id].luminance for g in items]
        lum_spread = max(lums) - min(lums)
        all_dark = all(l < 65 for l in lums)
        if all_dark:
            score = 92.0
        elif lum_spread >= 90:
            score = 94.0
        else:
            score = 87.0
    elif len(unique_non_neutral) == 1:
        only_fam = next(iter(unique_non_neutral))
        score = 91.0
        blues = [g for g in items if g.color_family == "blue"]
        if only_fam == "blue" and len(blues) >= 2:
            lums = [traits_map[g.id].luminance for g in blues]
            if max(lums) - min(lums) < 40:
                score -= 9.0
    elif len(unique_non_neutral) == 2:
        pair = frozenset(unique_non_neutral)
        if pair == frozenset({"blue", "red"}):
            score = 89.0 if any(traits_map[g.id].is_jeans for g in items) else 82.0
        elif pair == frozenset({"blue", "green"}):
            score = 87.0 if any(traits_map[g.id].is_jeans for g in items) else 80.0
        elif pair == frozenset({"blue", "warm"}):
            score = 85.0
        elif pair == frozenset({"green", "warm"}):
            score = 82.0
        elif pair == frozenset({"blue", "purple"}):
            score = 80.0
        elif pair == frozenset({"red", "green"}):
            score = 62.0
        elif pair == frozenset({"red", "warm"}):
            score = 64.0
        elif pair == frozenset({"red", "purple"}):
            score = 66.0
        elif pair == frozenset({"warm", "purple"}):
            score = 63.0
        else:
            score = 74.0
    else:
        score = 54.0 - 6.0 * (len(unique_non_neutral) - 3)

    has_dark = any(traits_map[g.id].is_dark_colored for g in items)
    has_light = any(traits_map[g.id].is_light_colored for g in items)
    if has_dark and has_light and len(unique_non_neutral) <= 2:
        score += 2.0

    return _clamp_score(score, cap=97.0)


def _score_style_and_occasion(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
    occasion: OccasionKey,
) -> int:
    score = 62.0
    styles = {g.style for g in items}

    for g in items:
        t = traits_map[g.id]

        if occasion == "work":
            if t.is_sweatpants:
                score -= 36.0
            if t.is_tank_or_crop:
                score -= 34.0
            if g.style == "sport":
                score -= 24.0
            if t.is_shorts_or_skirt and g.style in {"sport", "streetwear"}:
                score -= 18.0
            if g.style == "smart_casual":
                score += 14.0
            elif g.style == "casual":
                score += 5.0
            if t.is_sweater:
                score += 10.0
            if t.is_tshirt_or_polo and "polo" in f"{g.name} {g.subcategory}".lower():
                score += 12.0
            if t.is_long_sleeve and not t.is_graphic_or_raglan:
                score += 8.0
            if t.is_linen_or_light_trousers or (t.is_jeans and not t.is_baggy):
                score += 9.0
            if t.is_baggy and t.is_jeans:
                score -= 5.0
            if t.is_leather_jacket:
                score += 5.0
            if g.color_family in {"neutral", "blue"}:
                score += 3.0

        elif occasion == "streetwear":
            if g.style == "streetwear":
                score += 16.0
            elif g.style == "casual":
                score += 6.0
            if t.is_baggy:
                score += 12.0
            if t.is_sweatpants:
                score += 10.0
            if t.is_bomber:
                score += 12.0
            if t.is_graphic_or_raglan or t.is_tank_or_crop:
                score += 9.0
            if g.style == "smart_casual":
                score -= 8.0

        elif occasion == "sport":
            if g.style == "sport":
                score += 20.0
            elif g.style == "casual":
                score += 7.0
            if t.is_sweatpants or t.is_leggings:
                score += 16.0
            if t.is_tshirt_or_polo or t.is_sweater_or_hoodie:
                score += 6.0
            if t.is_leather_jacket:
                score -= 26.0
            if g.style == "evening":
                score -= 22.0
            if t.is_flared:
                score -= 16.0
            if g.style == "smart_casual":
                score -= 10.0

        elif occasion == "evening":
            # Penalize sport, sweatpants, graphic/raglan & streetwear heavily vs refined evening/casual/smart_casual pieces
            if t.is_sweatpants or t.is_leggings:
                score -= 40.0
            if g.style == "sport":
                score -= 32.0
            if g.style == "streetwear":
                score -= 18.0
            if t.is_graphic_or_raglan:
                score -= 16.0
            if t.is_baggy and t.is_jeans:
                score -= 12.0
            if t.is_bomber:
                score -= 10.0
            if "polo" in f"{g.name} {g.subcategory}".lower():
                score -= 6.0

            if g.style == "evening":
                score += 20.0
            elif g.style == "smart_casual":
                score += 12.0
            elif g.style == "casual" and not t.is_graphic_or_raglan and not t.is_baggy:
                score += 8.0

            if t.is_dark_colored or t.is_burgundy_or_red:
                score += 9.0
            if t.is_leather_jacket:
                score += 18.0
            if t.is_flared or g.category == "dress":
                score += 12.0
            elif t.is_jeans and t.is_dark_colored and not t.is_baggy:
                score += 10.0
            if (t.is_tank or t.is_sweater or (t.is_tshirt_or_polo and t.is_dark_colored)) and g.style in {"evening", "casual", "smart_casual"}:
                score += 8.0

        else:  # everyday
            if g.style in {"casual", "smart_casual"}:
                score += 9.0
            elif g.style == "streetwear":
                score += 7.0
            elif g.style == "sport":
                score -= 4.0
            elif g.style == "evening":
                score -= 3.0
            if t.is_jeans or t.is_linen_or_light_trousers:
                score += 6.0
            if t.is_sweatpants:
                score -= 6.0

    # Style cohesion across pieces
    if "sport" in styles and ("evening" in styles or "smart_casual" in styles):
        score -= 18.0
    if len(styles) == 1:
        score += 5.0
    elif (
        styles <= {"casual", "streetwear"}
        or styles <= {"casual", "smart_casual"}
        or styles <= {"smart_casual", "evening"}
        or styles <= {"casual", "evening"}
    ):
        score += 4.0

    if occasion == "streetwear" and len(items) >= 3:
        score += 4.0

    return _clamp_score(score, cap=97.0)


def _compute_total_score(w_score: int, c_score: int, s_score: int, fav_bonus: float) -> int:
    """Compute honest composite score; heavily weight weather when there is a major weather mismatch."""
    if w_score < 60:
        raw = 0.65 * w_score + 0.15 * c_score + 0.20 * s_score + fav_bonus
        cap = min(97.0, float(w_score) + 20.0)
        return _clamp_score(raw, cap=cap)
    raw = 0.45 * w_score + 0.25 * c_score + 0.30 * s_score + fav_bonus
    return _clamp_score(raw, cap=97.0)


def _single_item_prefilter_score(
    g: GarmentRead,
    traits: GarmentTraits,
    wx: WeatherContext,
    occasion: OccasionKey,
) -> float:
    """Fast per-item heuristic to keep combinatorial enumeration nimble on huge wardrobes."""
    s = 0.0
    if g.is_favorite:
        s += 3.0
    if wx.regime == "freezing":
        s += g.warmth_level * 4.0
        if traits.is_tank_or_crop or traits.is_shorts_or_skirt:
            s -= 15.0
    elif wx.regime == "hot":
        s += (6 - g.warmth_level) * 4.0
    elif wx.regime == "cool":
        s += 8.0 - abs(g.warmth_level - 3.5) * 3.0
        if wx.is_rainy and "rain_ok" in g.weather_tags:
            s += 8.0
    else:
        s += 8.0 - abs(g.warmth_level - 2.5) * 3.0

    if occasion == "work" and (traits.is_sweatpants or traits.is_tank_or_crop):
        s -= 15.0
    elif occasion == "evening":
        if traits.is_sweatpants or g.style == "sport" or traits.is_graphic_or_raglan:
            s -= 18.0
        if traits.is_leather_jacket or g.style == "evening" or traits.is_burgundy_or_red:
            s += 14.0
    elif occasion == "sport" and (traits.is_sweatpants or traits.is_leggings or g.style == "sport"):
        s += 12.0
    elif occasion == "streetwear" and (traits.is_baggy or g.style == "streetwear"):
        s += 10.0

    return s


def _make_outfit_hash(items: list[GarmentRead]) -> str:
    id_str = ",".join(str(g.id) for g in sorted(items, key=lambda x: x.id))
    return hashlib.sha1(id_str.encode("utf-8")).hexdigest()[:12]


def _generate_outfit_title(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
    wx: WeatherContext,
    occasion: OccasionKey,
    weather_score: int,
    locked_ids: set[int],
    used_titles: set[str],
    rank_idx: int,
) -> str:
    outer = next((g for g in items if g.category == "outerwear"), None)
    top = next((g for g in items if g.category == "top"), None)
    bottom = next((g for g in items if g.category == "bottom"), None)
    dress = next((g for g in items if g.category == "dress"), None)

    candidates: list[str] = []

    # Truthful title when user locked outerwear in hot weather (or severe mismatch)
    if outer is not None and (wx.regime == "hot" or (outer.id in locked_ids and weather_score < 65)):
        candidates.extend([
            f"Kombinace s uzamčenou bundou ({outer.subcategory.lower()})",
            f"S uzamčeným kouskem „{outer.name}“",
            f"Vrstvená kombinace s kouskem „{outer.subcategory.lower()}“",
        ])
    elif wx.regime == "freezing":
        if outer and traits_map[outer.id].is_winter_coat:
            candidates.append("Zimní vrstvení do mrazu")
        if top and traits_map[top.id].is_sweater:
            candidates.append("Hřejivá svetrová kombinace")
        elif top and traits_map[top.id].is_sweater_or_hoodie:
            candidates.append("Hřejivá zimní vrstva")
        if outer and traits_map[outer.id].is_leather_or_bomber:
            candidates.append("Městská zima v bundě")
        candidates.extend([
            "Teplá zimní kombinace",
            "Spolehlivá kombinace do mrazu",
            "Komfortní zimní vrstvení",
        ])
    elif wx.regime == "hot":
        bottom_light = bottom is not None and (
            traits_map[bottom.id].is_linen_or_light_trousers
            or traits_map[bottom.id].is_shorts_or_skirt
            or bottom.warmth_level <= 2
        )
        if dress:
            candidates.append("Vzdušné letní šaty")
        if bottom_light:
            candidates.append("Lehký letní minimalismus")
            candidates.append("Vzdušná letní kombinace")
        elif top and bottom:
            candidates.append(f"Letní kombinace: {top.subcategory.lower()} a {bottom.subcategory.lower()}")
        if top and traits_map[top.id].is_tank_or_crop:
            candidates.append("Svěží letní kombinace")
        candidates.extend([
            "Lehká kombinace do horka",
            "Letní městská pohoda",
            "Sluneční lehký outfit",
        ])
    elif wx.is_rainy:
        if outer:
            has_rain_ok = "rain_ok" in outer.weather_tags
            if has_rain_ok and bottom and traits_map[bottom.id].is_dark_colored:
                candidates.append(f"Do deště: {outer.subcategory.lower()} a tmavý základ")
            elif has_rain_ok:
                candidates.append(f"Do deště: {outer.subcategory.lower()} a praktický základ")
            else:
                candidates.append(f"S deštníkem: {outer.subcategory.lower()} a vrstvení")
        candidates.extend([
            "Praktická kombinace do deště",
            "Podzimní vrstvení do nepohody",
            "Spolehlivý podzimní outfit",
        ])
    elif wx.has_big_swing:
        candidates.extend([
            "Chytré cibulové vrstvení",
            "Od chladného rána po teplé odpoledne",
            "Přechodová vrstvená kombinace",
        ])

    if occasion == "work":
        candidates.extend([
            "Upravená kombinace do práce",
            "Čistý pracovní outfit",
            "Kancelářská klasika",
        ])
    elif occasion == "streetwear":
        if bottom and traits_map[bottom.id].is_baggy:
            candidates.append("Volná městská kombinace")
        candidates.extend([
            "Městský volný styl",
            "Moderní městské vrstvení",
            "Uvolněná kombinace do města",
        ])
    elif occasion == "sport":
        candidates.extend([
            "Maximální pohodlí na volný čas",
            "Pohodlná volnočasová sestava",
            "Uvolněný víkendový outfit",
        ])
    elif occasion == "evening":
        if outer and traits_map[outer.id].is_leather_jacket:
            candidates.append("Večerní kombinace s koženou bundou")
        candidates.extend([
            "Večerní kontrastní kombinace",
            "Stylový outfit na rande",
            "Elegantní večerní sestava",
        ])
    else:
        if outer and top and bottom:
            candidates.append(f"{outer.subcategory} a {bottom.subcategory.lower()}")
        elif top and bottom:
            candidates.append(f"{top.subcategory} a {bottom.subcategory.lower()}")
        candidates.extend([
            "Univerzální každodenní kombinace",
            "Vyvážená denní sestava",
            "Čistý městský základ",
        ])

    for raw in candidates:
        title = raw[0].upper() + raw[1:] if raw else "Stylová kombinace"
        if title not in used_titles:
            used_titles.add(title)
            return title

    fallback = f"Varianta #{rank_idx + 1} — {OCCASION_LABELS_CS.get(occasion, 'Běžný den')}"
    used_titles.add(fallback)
    return fallback


def _build_reasoning(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
    wx: WeatherContext,
    occasion: OccasionKey,
    color_score: int,
    style_score: int,
    locked_ids: set[int],
    variant_idx: int,
) -> str:
    outer = next((g for g in items if g.category == "outerwear"), None)
    tops = [g for g in items if g.category == "top"]
    bottom = next((g for g in items if g.category == "bottom"), None)
    dress = next((g for g in items if g.category == "dress"), None)
    has_rain_ok_outer = outer is not None and "rain_ok" in outer.weather_tags

    sentences: list[str] = []

    # Sentence 1: Honest weather & thermal fit with garment names in Czech quotes „...“
    if wx.regime == "hot" and outer is not None:
        base_desc = f" a „{tops[0].name}“" if tops else ""
        if outer.id in locked_ids:
            sentences.append(
                f"V letních {wx.temp_c:.0f} °C respektujeme uzamčený kousek „{outer.name}“{base_desc}, ale na přímém slunci v této vrstvě bude tepleji — doporučujeme ji přes poledne odložit."
            )
        else:
            sentences.append(
                f"Při {wx.temp_c:.0f} °C je kousek „{outer.name}“ teplejší volbou, proto ho kombinujeme s co nejlehčím základem."
            )
    elif wx.regime == "freezing":
        if outer and tops:
            if tops[0].warmth_level <= 2 and len(tops) == 1:
                sentences.append(
                    f"Při {wx.temp_c:.0f} °C (pocitově {wx.apparent_c:.0f} °C) chrání před zimou „{outer.name}“, ale kousek „{tops[0].name}“ je tenčí — pod bundu se v mrazu hodí spíše svetr nebo dlouhý rukáv."
                )
            elif outer.warmth_level < 5:
                sentences.append(
                    f"V mrazivých {wx.temp_c:.0f} °C kombinuje „{outer.name}“ a „{tops[0].name}“ slušné vrstvení, na delší pobyt venku je ale jistější plně zateplená zimní bunda."
                )
            else:
                openers = [
                    f"Při {wx.temp_c:.0f} °C (pocitově {wx.apparent_c:.0f} °C) vás spolehlivě zahřeje „{outer.name}“ v kombinaci s kouskem „{tops[0].name}“.",
                    f"Do zimních {wx.temp_c:.0f} °C tvoří „{outer.name}“ přes „{tops[0].name}“ hřejivou ochranu proti chladu i větru.",
                    f"Na mrazivý den ({wx.temp_c:.0f} °C) staví tato sestava na teplé vrstvě „{outer.name}“ a hřejivém základu „{tops[0].name}“.",
                ]
                sentences.append(openers[variant_idx % len(openers)])
        elif tops:
            sentences.append(
                f"Do mrazivých {wx.temp_c:.0f} °C jsme vybrali hřejivý základ „{tops[0].name}“, aby outfit držel teplo."
            )
        else:
            sentences.append(f"Kombinace z dostupných kusů přizpůsobená zimním {wx.temp_c:.0f} °C.")
    elif wx.is_rainy:
        prob_note = f" ({wx.precip_prob} % srážek)" if wx.precip_prob >= 20 else ""
        if outer and bottom:
            if has_rain_ok_outer:
                if tops and tops[0].warmth_level <= 2 and wx.eff_temp <= 10.0:
                    sentences.append(
                        f"Do deštivých {wx.temp_c:.0f} °C{prob_note} chrání před vlhkostí „{outer.name}“ spolu s kouskem „{bottom.name}“; pod bundu by ale v chladu více zahřál dlouhý rukáv než „{tops[0].name}“."
                    )
                else:
                    sentences.append(
                        f"Do deštivých {wx.temp_c:.0f} °C{prob_note} chrání před vlhkostí „{outer.name}“ spolu s kouskem „{bottom.name}“, které si lépe poradí s mokrem i větrem."
                    )
            else:
                # Truthful: outer does NOT have rain_ok!
                sentences.append(
                    f"Při {wx.temp_c:.0f} °C zahřeje „{outer.name}“ v kombinaci s kouskem „{bottom.name}“, tato svrchní vrstva ale není určena do silného deště — přibalte deštník."
                )
        elif outer:
            if has_rain_ok_outer:
                sentences.append(
                    f"V deštivém počasí ({wx.temp_c:.0f} °C) chrání před vlhkostí svrchní vrstva „{outer.name}“."
                )
            else:
                sentences.append(
                    f"Při {wx.temp_c:.0f} °C poskytne „{outer.name}“ základní vrstvu proti chladu, do silnějšího deště ale doporučujeme deštník."
                )
        else:
            sentences.append(f"V deštivých {wx.temp_c:.0f} °C drží sestava praktický základ a vyplatí se vzít deštník.")
    elif wx.has_big_swing:
        if outer and tops:
            sentences.append(
                f"Pro teplotní skok z ranních {wx.temp_min_c:.0f} °C na odpoledních {wx.temp_max_c:.0f} °C funguje chytré vrstvení: ráno zahřeje „{outer.name}“, přes den zůstanete v kousku „{tops[0].name}“."
            )
        elif tops:
            sentences.append(
                f"S ohledem na proměnlivý den ({wx.temp_min_c:.0f}–{wx.temp_max_c:.0f} °C) tvoří „{tops[0].name}“ univerzální základ."
            )
    elif wx.regime == "hot":
        if tops and bottom:
            bt = traits_map[bottom.id]
            bottom_is_airy = (
                bt.is_linen_or_light_trousers
                or bt.is_shorts_or_skirt
                or bottom.warmth_level <= 2
                or "breathable" in bottom.weather_tags
            )
            if bottom_is_airy and tops[0].warmth_level <= 2:
                sentences.append(
                    f"Do letních {wx.temp_c:.0f} °C je ideální lehká, prodyšná kombinace „{tops[0].name}“ a „{bottom.name}“ bez zbytečného přehřívání."
                )
            elif bt.is_jeans or bottom.warmth_level >= 3:
                sentences.append(
                    f"Při {wx.temp_c:.0f} °C poskytuje vzdušný horní díl „{tops[0].name}“ příjemnou lehkost; „{bottom.name}“ jsou teplejší materiál, takže na největší vedro jsou vzdušnější plátěné kalhoty nebo kraťasy."
                )
            else:
                sentences.append(
                    f"Do teplých {wx.temp_c:.0f} °C spojuje tato kombinace „{tops[0].name}“ a „{bottom.name}“ v lehký letní základ."
                )
        elif dress:
            sentences.append(
                f"V horkém letním dni ({wx.temp_c:.0f} °C) poskytne kousek „{dress.name}“ maximální vzdušnost a pohodlí."
            )
        elif tops:
            sentences.append(f"Do teplých {wx.temp_c:.0f} °C jsme zvolili co nejlehčí kousek „{tops[0].name}“.")
    else:
        if outer and tops:
            sentences.append(
                f"Při {wx.temp_c:.0f} °C spojuje „{outer.name}“ s vrstvou „{tops[0].name}“ příjemný tepelný komfort, který oceníte i po ochlazení."
            )
        elif tops and bottom:
            sentences.append(
                f"Pro příjemných {wx.temp_c:.0f} °C ({wx.condition_label.lower()}) je „{tops[0].name}“ a „{bottom.name}“ vyvážená volba bez nutnosti těžké bundy."
            )
        else:
            sentences.append(f"Sestava vybraná přesně pro aktuálních {wx.temp_c:.0f} °C ({wx.condition_label.lower()}).")

    # Sentence 2: Color harmony
    colors = list(dict.fromkeys(g.color_name.lower() for g in items if g.color_name))
    color_phrase = " + ".join(colors[:3]) if colors else "neutrálních tónů"
    if color_score >= 88:
        openers = [
            f"Barevné spojení ({color_phrase}) působí přirozeně, čistě a harmonicky.",
            f"Paleta {color_phrase} spolu výborně ladí a dodává celku promyšlený vzhled.",
            f"Kontrast a sladění tónů ({color_phrase}) fungují naprosto nenuceně.",
        ]
        sentences.append(openers[variant_idx % len(openers)])
    elif color_score >= 74:
        sentences.append(f"Barevná kombinace ({color_phrase}) drží pěknou rovnováhu pro běžné nošení.")
    else:
        sentences.append(f"Kombinace ({color_phrase}) je odvážnější, ale drží dohromady díky praktické siluetě.")

    # Sentence 3: Pure Czech occasion note
    occ_notes: dict[OccasionKey, list[str]] = {
        "work": [
            "Střih a vyznění kousků působí upraveně a spolehlivě obstojí v práci i ve škole.",
            "Čistá silueta se skvěle hodí do kanceláře, na schůzku i na přednášku.",
            "Upravený elegantně ležérní celek, ve kterém zvládnete celý pracovní den v pohodlí.",
        ],
        "streetwear": [
            "Silueta má moderní městský nádech a snadno ji doplníte teniskami nebo kšiltovkou.",
            "Uvolněné proporce dávají sestavě současný městský charakter.",
            "Sebevědomá městská kombinace, která nepůsobí křečovitě.",
        ],
        "sport": [
            "Důraz je na volnost pohybu a celodenní pohodlí bez kompromisů.",
            "Měkké a pohodlné vrstvy jsou ideální na volný den, procházku i cestování.",
            "Nenáročná volnočasová kombinace zaměřená čistě na komfort.",
        ],
        "evening": [
            "Tmavší akcenty a čistší linie vytvářejí sebevědomou kombinaci na večer či rande.",
            "Výraznější silueta funguje skvěle na večeři, skleničku i večerní program ve městě.",
            "Elegantně ležérní sestava, která vynikne po setmění.",
        ],
        "everyday": [
            "Praktický, snadno nositelný základ, ve kterém se budete cítit přirozeně celý den.",
            "Vyvážená každodenní kombinace, která zvládne ranní pochůzky i odpolední kávu.",
            "Spolehlivá civilní sestava s dobrým poměrem stylu a pohodlí.",
        ],
    }
    if style_score < 70:
        sentences.append(
            "Z hlediska dress codu jde spíše o volnější kompromis, který vychází z aktuálního výběru v šatníku."
        )
    else:
        variants = occ_notes[occasion]
        sentences.append(variants[variant_idx % len(variants)])

    return " ".join(sentences)


def _build_tips_and_missing(
    items: list[GarmentRead],
    traits_map: dict[int, GarmentTraits],
    all_available: list[GarmentRead],
    locked_ids: set[int],
    wx: WeatherContext,
    occasion: OccasionKey,
) -> tuple[list[str], list[str]]:
    tips: list[str] = []
    missing: list[str] = []

    available_cats = {g.category for g in all_available}
    included_cats = {g.category for g in items}
    outerwears = [g for g in items if g.category == "outerwear"]
    has_rain_ok_outer = any("rain_ok" in g.weather_tags for g in outerwears)

    # Honest tip when selected jacket is NOT rain_ok in rainy conditions
    if wx.is_rainy and outerwears and not has_rain_ok_outer:
        tips.append("Vybraná bunda není do silného deště — vezměte si deštník.")

    # Missing essentials — evaluate HOT weather BEFORE evening so summer NEVER suggests ankle boots!
    if "shoes" not in available_cats:
        missing.append("Obuv")
        if wx.regime == "hot" or wx.temp_c >= 24.0:
            if occasion == "evening":
                tips.append(
                    "V šatníku zatím nemáte obuv — k večerní kombinaci do tepla sednou elegantní sandály, páskové boty nebo lehké mokasíny."
                )
            else:
                tips.append(
                    "V šatníku chybí obuv — do horka se k této kombinaci hodí lehké plátěné tenisky nebo sandály."
                )
        elif wx.regime == "freezing" or wx.is_snowy:
            tips.append("V šatníku zatím nemáte obuv — k tomuto outfitu by seděly zateplené kotníkové boty.")
        elif wx.is_rainy:
            tips.append("V šatníku chybí obuv — v dešti doplňte nepromokavé kotníkové boty nebo kožené tenisky.")
        elif occasion == "evening":
            tips.append("Doplňte čisté černé kotníkové boty nebo minimalistické mokasíny (obuv zatím nemáte nahranou).")
        else:
            tips.append("V šatníku zatím chybí obuv — snadno ji doplníte čistými teniskami.")

    if wx.outerwear_need == "required" and "outerwear" not in included_cats:
        missing.append("Teplá svrchní vrstva" if wx.regime == "freezing" else "Nepromokavá / přechodová bunda")
        tips.append("Chybí vhodná bunda pro dnešní počasí — zvažte přidání svrchní vrstvy do šatníku.")

    if "bottom" not in included_cats and "dress" not in included_cats:
        missing.append("Spodní díl")
    if "top" not in included_cats and "dress" not in included_cats:
        missing.append("Vrchní díl")

    # Weather practical tips
    if wx.is_rainy and not any("deštník" in t.lower() for t in tips):
        if wx.precip_prob >= 20:
            tips.append(f"Pravděpodobnost srážek je {wx.precip_prob} % — určitě přibalte skládací deštník.")
        else:
            tips.append("Venku aktuálně prší — určitě přibalte skládací deštník.")
    elif wx.is_snowy:
        tips.append("Venku sněží — čepice, šála a rukavice udrží tepelný komfort i ve větru.")
    elif wx.has_big_swing:
        tips.append(
            f"Ráno bude jen {wx.temp_min_c:.0f} °C, ale odpoledne až {wx.temp_max_c:.0f} °C — vrchní vrstvu přes den snadno odložíte."
        )
    elif wx.is_windy:
        tips.append(f"Vítr dosahuje {wx.wind_kmh:.0f} km/h — zapnutá svrchní vrstva nebo šála se vyplatí.")
    elif wx.regime == "hot":
        tips.append("V horku nezapomeňte na sluneční brýle a pitný režim.")

    # Locked item weather-clash friendly notes (gender-neutral Czech phrasing)
    for g in items:
        if g.id not in locked_ids:
            continue
        t = traits_map[g.id]
        if wx.regime == "hot" and g.category == "outerwear" and g.warmth_level >= 3:
            tips.insert(
                0,
                f"Respektujeme uzamčený kousek „{g.name}“, ale při {wx.temp_c:.0f} °C doporučujeme tuto vrstvu přes poledne raději odložit.",
            )
        elif wx.regime == "freezing" and t.is_tank_or_crop:
            tips.insert(
                0,
                f"Uzamčený lehký kousek „{g.name}“ jsme v mrazu vyvážili teplejší vrstvou — venku mějte bundu dobře zapnutou.",
            )

    return (tips[:3], missing)


def recommend_outfits(
    garments: list[GarmentRead],
    weather: WeatherReport,
    occasion: OccasionKey = "everyday",
    locked_garment_ids: Optional[list[int]] = None,
    exclude_garment_ids: Optional[list[int]] = None,
    count: int = 3,
    seed: Optional[int] = None,
) -> OutfitRecommendResponse:
    """Recommend up to `count` diverse, weather- & style-aware outfits strictly sorted by score."""
    wx = _build_weather_context(weather, occasion=occasion)
    wardrobe_warnings: list[str] = []

    garments_by_id = {g.id: g for g in garments}
    raw_locked = list(dict.fromkeys(locked_garment_ids or []))
    excluded_set = set(exclude_garment_ids or [])

    locked_items: list[GarmentRead] = []
    missing_locked = False
    for lid in raw_locked:
        g = garments_by_id.get(lid)
        if g is None:
            missing_locked = True
            continue
        locked_items.append(g)
        excluded_set.discard(lid)

    if missing_locked:
        wardrobe_warnings.append("Některý z uzamčených kusů už v šatníku neexistuje a byl přeskočen.")

    # Check warnings on locked items (laundry / extreme weather, natural Czech gender agreement)
    for g in locked_items:
        if g.in_laundry:
            wardrobe_warnings.append(
                f"Uzamčený kus „{g.name}“ je označen jako v prádle — v návrzích ho přesto respektujeme."
            )
        if wx.regime == "hot" and g.category == "outerwear" and g.warmth_level >= 3:
            wardrobe_warnings.append(
                f"Uzamkli jste „{g.name}“, ale venku je {wx.temp_c:.0f} °C — na přímém slunci v této vrstvě může být horko."
            )

    locked_ids = {g.id for g in locked_items}
    laundry_count = sum(1 for g in garments if g.in_laundry)

    if not garments:
        wardrobe_warnings.append(
            "Váš šatník je zatím prázdný. Nahrajte fotky oblečení nebo naimportujte vzorový šatník."
        )
        return OutfitRecommendResponse(
            weather=weather,
            outfits=[],
            wardrobe_warnings=wardrobe_warnings,
        )

    available = [
        g for g in garments if (g.id in locked_ids) or (not g.in_laundry and g.id not in excluded_set)
    ]

    if laundry_count > 0:
        if laundry_count == 1:
            wardrobe_warnings.append("1 kus oblečení je momentálně v prádle a není zahrnut v návrzích.")
        elif 2 <= laundry_count <= 4:
            wardrobe_warnings.append(f"{laundry_count} kusy oblečení jsou momentálně v prádle a nejsou zahrnuty v návrzích.")
        else:
            wardrobe_warnings.append(f"{laundry_count} kusů oblečení je momentálně v prádle a nejsou zahrnuty v návrzích.")

    if len(available) < 3:
        wardrobe_warnings.append(
            "K dispozici jsou méně než 3 kusy oblečení — přidejte další kousky pro pestřejší kombinace."
        )

    if not available:
        wardrobe_warnings.append("Všechny kusy jsou v prádle nebo vyřazeny z aktuálního výběru.")
        return OutfitRecommendResponse(
            weather=weather,
            outfits=[],
            wardrobe_warnings=wardrobe_warnings,
        )

    traits_map = {g.id: _extract_traits(g) for g in available}

    def _bucket(cat: str, limit: int) -> list[GarmentRead]:
        pool = [g for g in available if g.category == cat and g.id not in locked_ids]
        pool.sort(
            key=lambda g: _single_item_prefilter_score(g, traits_map[g.id], wx, occasion),
            reverse=True,
        )
        return pool[:limit]

    locked_by_cat: dict[str, list[GarmentRead]] = {}
    for g in locked_items:
        locked_by_cat.setdefault(g.category, []).append(g)

    tops_pool = _bucket("top", 14)
    bottoms_pool = _bucket("bottom", 12)
    outer_pool = _bucket("outerwear", 8)
    dress_pool = _bucket("dress", 6)
    shoes_pool = _bucket("shoes", 4)
    acc_pool = _bucket("accessory", 3)

    # For „Do práce / školy“ (work), exclude casual/lounge categories from unlocked candidates
    # whenever suitable work alternatives exist (locked items are always preserved).
    if occasion == "work":
        non_crop_tops = [g for g in tops_pool if not traits_map[g.id].is_crop]
        if non_crop_tops:
            tops_pool = non_crop_tops
        work_sleeved_tops = [g for g in tops_pool if not traits_map[g.id].is_tank_or_crop]
        if len(work_sleeved_tops) >= 2:
            tops_pool = work_sleeved_tops

        work_bottoms = [
            g
            for g in bottoms_pool
            if not traits_map[g.id].is_sweatpants and not traits_map[g.id].is_leggings
        ]
        if work_bottoms:
            bottoms_pool = work_bottoms

    if "outerwear" in locked_by_cat:
        outer_choices: list[Optional[GarmentRead]] = [None]
    elif wx.outerwear_need == "avoid":
        outer_choices = [None]
    elif wx.outerwear_need == "required":
        outer_choices = list(outer_pool) if outer_pool else [None]
    else:
        filtered_outer = [
            g for g in outer_pool if not (wx.regime == "mild" and g.warmth_level >= 5)
        ]
        outer_choices = [None] + filtered_outer

    best_shoes: list[Optional[GarmentRead]] = [None]
    if "shoes" not in locked_by_cat and shoes_pool:
        best_shoes = [shoes_pool[0]]
    best_acc: list[Optional[GarmentRead]] = [None]
    if "accessory" not in locked_by_cat and acc_pool and (wx.regime == "freezing" or wx.regime == "hot"):
        best_acc = [acc_pool[0], None]

    raw_candidates: list[list[GarmentRead]] = []
    seen_hashes: set[str] = set()

    def _add_candidate(extra: list[GarmentRead]) -> None:
        merged_map: dict[int, GarmentRead] = {g.id: g for g in locked_items}
        for g in extra:
            merged_map[g.id] = g
        combo = _sort_layers(list(merged_map.values()))
        if not combo:
            return
        h = _make_outfit_hash(combo)
        if h not in seen_hashes:
            seen_hashes.add(h)
            raw_candidates.append(combo)

    has_locked_dress = "dress" in locked_by_cat
    has_locked_top = "top" in locked_by_cat
    has_locked_bottom = "bottom" in locked_by_cat

    if not has_locked_dress:
        if has_locked_top:
            locked_tops = locked_by_cat["top"]
            top_opts: list[list[GarmentRead]] = [[]]
            if wx.regime == "freezing" and all(traits_map[t.id].is_tank_or_crop for t in locked_tops):
                warm_mids = [t for t in tops_pool if traits_map[t.id].is_sweater_or_hoodie][:3]
                for mid in warm_mids:
                    top_opts.append([mid])
        elif tops_pool:
            top_opts = [[t] for t in tops_pool]
        else:
            top_opts = [[]]

        if has_locked_bottom:
            bottom_opts: list[Optional[GarmentRead]] = [None]
        elif bottoms_pool:
            bottom_opts = list(bottoms_pool)
        else:
            bottom_opts = [None]

        for t_list, b_item, o_item, sh_item in itertools.product(
            top_opts, bottom_opts, outer_choices, best_shoes
        ):
            extra: list[GarmentRead] = list(t_list)
            if b_item is not None:
                extra.append(b_item)
            if o_item is not None:
                extra.append(o_item)
            if sh_item is not None:
                extra.append(sh_item)
            if best_acc[0] is not None:
                extra.append(best_acc[0])
            _add_candidate(extra)

    if has_locked_dress or (dress_pool and not has_locked_bottom and not has_locked_top):
        d_opts: list[Optional[GarmentRead]] = [None] if has_locked_dress else list(dress_pool)
        for d_item, o_item, sh_item in itertools.product(d_opts, outer_choices, best_shoes):
            extra = []
            if d_item is not None:
                extra.append(d_item)
            if o_item is not None:
                extra.append(o_item)
            if sh_item is not None:
                extra.append(sh_item)
            _add_candidate(extra)

    if not raw_candidates and locked_items:
        _add_candidate([])

    @dataclass
    class ScoredCandidate:
        items: list[GarmentRead]
        id_hash: str
        weather_score: int
        color_score: int
        style_score: int
        total_score: int
        rank_score: float

    scored: list[ScoredCandidate] = []
    for combo in raw_candidates:
        w_score = _score_weather_fit(combo, traits_map, wx, occasion)
        c_score = _score_color_harmony(combo, traits_map)
        s_score = _score_style_and_occasion(combo, traits_map, occasion)

        fav_bonus = 1.2 if any(g.is_favorite for g in combo) else 0.0
        fresh_bonus = 0.5 if any(g.times_worn == 0 for g in combo) else 0.0
        total_int = _compute_total_score(w_score, c_score, s_score, fav_bonus)
        rank_score = float(total_int) + 0.01 * w_score + 0.005 * s_score + fresh_bonus * 0.1

        scored.append(
            ScoredCandidate(
                items=combo,
                id_hash=_make_outfit_hash(combo),
                weather_score=w_score,
                color_score=c_score,
                style_score=s_score,
                total_score=total_int,
                rank_score=rank_score,
            )
        )

    if not scored:
        return OutfitRecommendResponse(
            weather=weather,
            outfits=[],
            wardrobe_warnings=wardrobe_warnings,
        )

    scored.sort(
        key=lambda c: (c.total_score, c.weather_score, c.style_score, c.color_score, c.id_hash),
        reverse=True,
    )

    def _pick_diverse_from(
        pool: list[ScoredCandidate],
        target_count: int,
        rng: Optional[random.Random] = None,
        anchor: Optional[ScoredCandidate] = None,
    ) -> list[ScoredCandidate]:
        remaining = list(pool)
        picked: list[ScoredCandidate] = []

        if anchor is not None:
            picked.append(anchor)
            remaining = [c for c in remaining if c.id_hash != anchor.id_hash]

        while len(picked) < target_count and remaining:
            if not picked:
                picked.append(remaining.pop(0))
                continue

            used_tops = {
                g.id for sel in picked for g in sel.items if g.category == "top" and g.id not in locked_ids
            }
            used_bottoms = {
                g.id for sel in picked for g in sel.items if g.category == "bottom" and g.id not in locked_ids
            }
            used_outers = {
                g.id for sel in picked for g in sel.items if g.category == "outerwear" and g.id not in locked_ids
            }
            used_dresses = {
                g.id for sel in picked for g in sel.items if g.category == "dress" and g.id not in locked_ids
            }

            best_idx = 0
            best_div_score = -1e9
            for idx, cand in enumerate(remaining[:120]):
                penalty = 0.0
                for g in cand.items:
                    if g.id in locked_ids:
                        continue
                    if g.category == "top" and g.id in used_tops:
                        penalty += 17.0
                    elif g.category == "bottom" and g.id in used_bottoms:
                        penalty += 17.0
                    elif g.category == "outerwear" and g.id in used_outers:
                        penalty += 9.0
                    elif g.category == "dress" and g.id in used_dresses:
                        penalty += 20.0
                jitter = rng.uniform(-3.5, 3.5) if rng is not None else 0.0
                div_score = cand.rank_score - penalty + jitter
                if div_score > best_div_score:
                    best_div_score = div_score
                    best_idx = idx

            picked.append(remaining.pop(best_idx))

        return picked

    # Baseline selection (seed None or seed <= 1)
    baseline = _pick_diverse_from(scored, min(count, len(scored)))

    if seed is None or seed <= 1 or len(scored) <= count:
        selected = baseline
    else:
        # Build quality pool of genuinely good candidates so „Jiná kombinace“
        # rotates deterministically across distinct Variant #1 anchors on seed=2, 3, 4, 5...
        # while guaranteeing strictly descending `score` order within every 3-card response!
        best_total = scored[0].total_score
        best_weather = scored[0].weather_score
        quality_pool = [
            c
            for c in scored
            if c.total_score >= best_total - 16 and c.weather_score >= best_weather - 14
        ]
        if len(quality_pool) < count:
            quality_pool = scored[: max(count * 3, 9)]

        def _cand_key(c: ScoredCandidate) -> tuple[int, int, int, int, str]:
            return (c.total_score, c.weather_score, c.style_score, c.color_score, c.id_hash)

        # Valid anchors: candidates in quality_pool that have at least (count - 1) candidates
        # strictly lower-ranked in quality_pool, so anchor is guaranteed to remain Variant #1
        # after strict descending sort!
        max_anchor_idx = max(0, len(quality_pool) - count)
        anchor_candidates = quality_pool[: min(max_anchor_idx + 1, 8)]
        if not anchor_candidates:
            anchor_candidates = quality_pool[:1]

        anchor_idx = (seed - 1) % len(anchor_candidates)
        anchor = anchor_candidates[anchor_idx]
        anchor_key = _cand_key(anchor)

        # Companions strictly at or below anchor's rank keep anchor at position 0 after sorting!
        lower_pool = [c for c in quality_pool if _cand_key(c) < anchor_key]
        rng = random.Random(seed)
        if len(lower_pool) >= count - 1:
            selected = _pick_diverse_from(
                [anchor] + lower_pool,
                min(count, 1 + len(lower_pool)),
                rng=rng,
                anchor=anchor,
            )
        else:
            selected = _pick_diverse_from(
                quality_pool,
                min(count, len(quality_pool)),
                rng=rng,
                anchor=anchor,
            )

    # CRITICAL INVARIANT: Always return outfits strictly sorted descending by displayed `score`!
    selected.sort(
        key=lambda c: (c.total_score, c.weather_score, c.style_score, c.color_score, c.id_hash),
        reverse=True,
    )

    suggestions: list[OutfitSuggestion] = []
    used_titles: set[str] = set()

    for idx, cand in enumerate(selected):
        title = _generate_outfit_title(
            cand.items,
            traits_map,
            wx,
            occasion,
            cand.weather_score,
            locked_ids,
            used_titles,
            idx,
        )
        reasoning = _build_reasoning(
            cand.items,
            traits_map,
            wx,
            occasion,
            cand.color_score,
            cand.style_score,
            locked_ids,
            idx,
        )
        tips, missing_cats = _build_tips_and_missing(
            cand.items,
            traits_map,
            available,
            locked_ids,
            wx,
            occasion,
        )
        suggestions.append(
            OutfitSuggestion(
                id_hash=cand.id_hash,
                title=title,
                occasion=occasion,
                items=cand.items,
                score=cand.total_score,
                weather_fit_score=cand.weather_score,
                color_harmony_score=cand.color_score,
                style_score=cand.style_score,
                reasoning=reasoning,
                tips=tips,
                missing_categories=missing_cats,
            )
        )

    return OutfitRecommendResponse(
        weather=weather,
        outfits=suggestions,
        wardrobe_warnings=wardrobe_warnings,
    )
