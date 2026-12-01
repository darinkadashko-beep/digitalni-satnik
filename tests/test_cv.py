from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.config import SAMPLE_PHOTOS_DIR
from app.cv.classifier import format_czech_garment_name
from app.cv.image_processor import (
    CARD_BG_RGB,
    CARD_FILL_RATIO,
    CARD_HEIGHT,
    CARD_WIDE_FILL_RATIO,
    CARD_WIDTH,
    CUTOUT_MAX_DIM,
    _build_studio_card,
    _classify_rgb_color,
    process_garment_image,
)
from app.cv.pipeline import analyze_garment_image, get_cv_status, warmup_cv_model
from app.schemas import CVAnalysisResult

# Ground-truth main categories for all 20 sample photos in sample_photos/
EXPECTED_MAIN_CATEGORIES: Dict[str, str] = {
    "917691283_1146602627778845_702646914523083179_n.jpg": "top",        # Béžové polo tričko
    "921181886_1556563436235720_773121073611681669_n.jpg": "bottom",     # Modré/šedomodré baggy džíny
    "922286651_1170159098726312_4856270835621517766_n.jpg": "bottom",    # Černé tepláky s potiskem
    "923354831_1142505344839272_7319670438331104948_n.jpg": "bottom",    # Šedé tepláky
    "925237913_2336543563800150_5915991441800789429_n.jpg": "bottom",    # Tmavě modré džíny
    "925482594_1696944145176220_4376966339441190654_n.jpg": "top",       # Tmavě šedé halter tílko
    "925727909_1838980293910703_3888139424534376567_n.jpg": "top",       # Černé tričko
    "925844359_1499490865435101_5820690930521421368_n.jpg": "bottom",    # Černé zvonové džíny
    "926783965_2788750061641639_5881656256133824472_n.jpg": "outerwear", # Olivová zimní bunda s kožíškem
    "926869266_1762121301971973_1870592290446428446_n.jpg": "top",       # Modrý džínový crop top
    "926935228_1498655748799116_6286886960037311545_n.jpg": "top",       # Tričko s dlouhým rukávem (raglan)
    "927982723_977385611770252_2724040730292288009_n.jpg": "outerwear",  # Tmavě hnědá kožená bunda
    "928139705_1079221561844327_6608317088503951777_n.jpg": "top",       # Krémový svetr
    "929010284_1883439335998595_8981596931561587378_n.jpg": "bottom",    # Světle modré džíny
    "929311899_2579980609190477_6967992891491163488_n.jpg": "bottom",    # Bílé plátěné kalhoty
    "929411319_2296595261159445_4418150951177121268_n.jpg": "top",       # Vínové tílko
    "929889147_1395372919117667_264047992004866400_n.jpg": "top",        # Bílé tričko s dlouhým rukávem
    "930408307_4667786036838105_5172932546555658594_n.jpg": "bottom",    # Černé legíny
    "930495483_1415624980339962_3054087481083323007_n.jpg": "outerwear", # Černá kožešinová bomber bunda
    "930720844_1718243853056484_3999504007274479714_n.jpg": "bottom",    # Modré/tmavě modré džíny
}

VALID_WEATHER_TAGS = {"rain_ok", "wind_ok", "breathable", "layerable"}
HEX_RE = re.compile(r"^#[0-9A-F]{6}$")


def test_cv_status_and_warmup() -> None:
    warmup_cv_model()
    status = get_cv_status()
    assert status["model_name"] == "patrickjohncyh/fashion-clip"
    assert status["device"] in ("cuda", "cpu")
    assert status["ready"] is True


def test_czech_garment_name_agreement() -> None:
    assert format_czech_garment_name("Béžová", "Polo tričko", "n") == "Béžové polo tričko"
    assert format_czech_garment_name("Olivová", "Zimní bunda", "f") == "Olivová zimní bunda"
    assert format_czech_garment_name("Krémová", "Svetr", "m") == "Krémový svetr"
    assert format_czech_garment_name("Tmavě hnědá", "Kožená bunda", "f") == "Tmavě hnědá kožená bunda"
    assert format_czech_garment_name("Vínová", "Tílko", "n") == "Vínové tílko"
    assert format_czech_garment_name("Světle modrá", "Džíny", "p") == "Světle modré džíny"
    assert format_czech_garment_name("Černá", "Tepláky", "p") == "Černé tepláky"
    assert format_czech_garment_name("Modrá", "Crop top", "m") == "Modrý crop top"
    assert format_czech_garment_name("Bílá", "Plátěné kalhoty", "p") == "Bílé plátěné kalhoty"


@pytest.mark.parametrize(
    "rgb,expected_name,expected_family",
    [
        ((18, 18, 20), "Černá", "neutral"),
        ((72, 76, 82), "Tmavě šedá", "neutral"),
        ((128, 128, 128), "Šedá", "neutral"),
        ((240, 240, 238), "Bílá", "neutral"),
        ((232, 226, 208), "Krémová", "neutral"),
        ((185, 168, 145), "Béžová", "neutral"),
        ((130, 82, 52), "Hnědá", "neutral"),
        ((62, 38, 28), "Tmavě hnědá", "neutral"),
        ((95, 96, 65), "Olivová", "green"),
        ((40, 140, 68), "Zelená", "green"),
        ((145, 185, 220), "Světle modrá", "blue"),
        ((55, 110, 175), "Modrá", "blue"),
        ((25, 42, 78), "Tmavě modrá", "blue"),
        ((118, 16, 40), "Vínová", "red"),
        ((210, 35, 35), "Červená", "red"),
        ((235, 145, 175), "Růžová", "red"),
        ((235, 205, 50), "Žlutá", "warm"),
        ((230, 120, 35), "Oranžová", "warm"),
        ((125, 65, 165), "Fialová", "purple"),
    ],
)
def test_color_classifier_all_19_colors(
    rgb: tuple[int, int, int], expected_name: str, expected_family: str
) -> None:
    name, family = _classify_rgb_color(*rgb)
    assert name == expected_name, f"RGB {rgb}: expected {expected_name}, got {name}"
    assert family == expected_family, f"RGB {rgb}: expected family {expected_family}, got {family}"


def test_analyze_all_20_sample_photos(tmp_path: Path) -> None:
    photos = sorted(SAMPLE_PHOTOS_DIR.glob("*.jpg"))
    assert len(photos) == 20, f"Expected 20 sample photos in {SAMPLE_PHOTOS_DIR}, found {len(photos)}"

    warmup_cv_model()

    header = (
        f"\n{'#':>2} | {'Soubor':<14} | {'Suggested name':<34} | {'Cat':<9} | "
        f"{'Subcategory':<24} | {'Barva':<12} | {'Hex':<7} | {'W':>1} | "
        f"{'Sezóna':<13} | {'Styl':<12} | {'Conf':>4} | {'FG%':>4} | OK"
    )
    print(header)
    print("-" * len(header))

    correct_main = 0
    results_by_file: Dict[str, CVAnalysisResult] = {}

    for idx, photo in enumerate(photos):
        res = analyze_garment_image(photo, tmp_path, item_uid=f"sample_{idx:02d}")
        results_by_file[photo.name] = res

        # Validate schema fields
        assert isinstance(res, CVAnalysisResult)
        assert res.suggested_name and len(res.suggested_name) >= 3
        assert HEX_RE.match(res.color_hex), f"Invalid hex: {res.color_hex}"
        assert 1 <= res.warmth_level <= 5
        assert 0.0 <= res.confidence <= 1.0
        assert len(res.top_predictions) == 3
        assert res.top_predictions[0].score == pytest.approx(res.confidence, abs=1e-4)
        scores = [c.score for c in res.top_predictions]
        assert scores == sorted(scores, reverse=True)
        assert set(res.weather_tags).issubset(VALID_WEATHER_TAGS)
        assert res.model_used == "patrickjohncyh/fashion-clip"

        # Validate generated image files & masks
        orig_path = tmp_path / res.original_filename
        cutout_path = tmp_path / res.processed_filename
        card_path = tmp_path / res.thumb_filename
        assert orig_path.exists() and orig_path.stat().st_size > 1024
        assert cutout_path.exists() and cutout_path.stat().st_size > 1024
        assert card_path.exists() and card_path.stat().st_size > 1024

        with Image.open(cutout_path) as cut:
            assert cut.mode == "RGBA"
            assert max(cut.width, cut.height) <= CUTOUT_MAX_DIM
            alpha = np.array(cut.getchannel("A"), dtype=np.uint8)
            fg_ratio = float((alpha > 20).mean())
            assert 0.10 <= fg_ratio <= 0.90, (
                f"{photo.name}: fg_ratio={fg_ratio:.3f} out of [0.10, 0.90]"
            )

        with Image.open(card_path) as card:
            assert card.size == (CARD_WIDTH, CARD_HEIGHT), (
                f"{photo.name}: expected card size {(CARD_WIDTH, CARD_HEIGHT)}, got {card.size}"
            )

        expected_cat = EXPECTED_MAIN_CATEGORIES[photo.name]
        is_ok = res.category == expected_cat
        if is_ok:
            correct_main += 1

        print(
            f"{idx:2d} | {photo.name[:14]:<14} | {res.suggested_name:<34} | {res.category:<9} | "
            f"{res.subcategory:<24} | {res.color_name:<12} | {res.color_hex:<7} | {res.warmth_level:>1} | "
            f"{res.season:<13} | {res.style:<12} | {res.confidence:4.2f} | {fg_ratio*100:3.0f}% | "
            f"{'OK' if is_ok else f'MISS({expected_cat})'}"
        )

    print(f"\nHlavní kategorie správně: {correct_main}/20 ({correct_main / 20 * 100:.0f}%)")
    assert correct_main >= 18, f"Expected at least 18/20 main categories correct, got {correct_main}/20"

    # Key sanity checks on sample items, weather_tags, and season rules
    winter_jacket = results_by_file["926783965_2788750061641639_5881656256133824472_n.jpg"]
    assert winter_jacket.category == "outerwear"
    assert winter_jacket.subcategory == "Zimní bunda"
    assert winter_jacket.color_name == "Olivová"
    assert "rain_ok" in winter_jacket.weather_tags
    assert "wind_ok" in winter_jacket.weather_tags

    leather = results_by_file["927982723_977385611770252_2724040730292288009_n.jpg"]
    assert leather.subcategory == "Kožená bunda"
    assert "rain_ok" not in leather.weather_tags
    assert "wind_ok" in leather.weather_tags

    bomber = results_by_file["930495483_1415624980339962_3054087481083323007_n.jpg"]
    assert bomber.subcategory == "Bomber bunda"
    assert "rain_ok" not in bomber.weather_tags
    assert "wind_ok" in bomber.weather_tags

    sweater = results_by_file["928139705_1079221561844327_6608317088503951777_n.jpg"]
    assert sweater.subcategory == "Svetr"
    assert sweater.color_name == "Krémová"
    assert sweater.warmth_level == 4
    assert "layerable" in sweater.weather_tags
    assert sweater.season == "winter"

    assert results_by_file["926869266_1762121301971973_1870592290446428446_n.jpg"].category == "top"
    assert results_by_file["929311899_2579980609190477_6967992891491163488_n.jpg"].category == "bottom"
    assert results_by_file["929311899_2579980609190477_6967992891491163488_n.jpg"].color_name in ("Bílá", "Krémová")
    assert results_by_file["929411319_2296595261159445_4418150951177121268_n.jpg"].color_name == "Vínová"
    assert results_by_file["929889147_1395372919117667_264047992004866400_n.jpg"].color_name == "Bílá"


def test_studio_card_wide_garment_optical_balance() -> None:
    """Wide/short garments (bbox_w / bbox_h > 1.25) fill ~86% card width; normal/tall stay at ~78%."""
    def measure_garment_span(card: Image.Image) -> tuple[int, int]:
        arr = np.array(card, dtype=np.int16)
        bg = np.array(CARD_BG_RGB, dtype=np.int16)
        # Solid garment swatch (dark navy) easily separated from studio bg + subtle shadow
        dist = np.abs(arr - bg).max(axis=2)
        ys, xs = np.where(dist > 80)
        assert xs.size > 0 and ys.size > 0
        return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)

    wide_rgba = Image.new("RGBA", (320, 200), (25, 45, 95, 255))  # aspect 1.60 > 1.25
    wide_card = _build_studio_card(wide_rgba)
    wide_w, _ = measure_garment_span(wide_card)
    expected_wide_w = int(round(CARD_WIDTH * CARD_WIDE_FILL_RATIO))
    assert abs(wide_w - expected_wide_w) <= 4, f"Expected wide width ~{expected_wide_w}, got {wide_w}"

    square_rgba = Image.new("RGBA", (240, 240), (25, 45, 95, 255))  # aspect 1.00 <= 1.25
    square_card = _build_studio_card(square_rgba)
    sq_w, _ = measure_garment_span(square_card)
    expected_std_w = int(round(CARD_WIDTH * CARD_FILL_RATIO))
    assert abs(sq_w - expected_std_w) <= 4, f"Expected standard width ~{expected_std_w}, got {sq_w}"

    tall_rgba = Image.new("RGBA", (220, 400), (25, 45, 95, 255))  # aspect 0.55 <= 1.25
    tall_card = _build_studio_card(tall_rgba)
    _, tall_h = measure_garment_span(tall_card)
    expected_tall_h = int(round(CARD_HEIGHT * CARD_FILL_RATIO))
    assert abs(tall_h - expected_tall_h) <= 4, f"Expected tall height ~{expected_tall_h}, got {tall_h}"


def test_cluttered_background_fallback(tmp_path: Path) -> None:
    """Verify non-uniform cluttered background triggers GrabCut/safe fallback cleanly."""
    rng = np.random.default_rng(123)
    bg = rng.integers(30, 220, size=(420, 340, 3), dtype=np.uint8)
    img = Image.fromarray(bg, mode="RGB")
    draw = ImageDraw.Draw(img)
    # Draw a distinct red sweater-like shape in center
    draw.rectangle((85, 80, 255, 340), fill=(170, 28, 36))
    src = tmp_path / "cluttered.jpg"
    img.save(src, format="JPEG", quality=92)

    out_dir = tmp_path / "out"
    proc = process_garment_image(src, out_dir, item_uid="clut01")
    assert proc.cutout_path.exists()
    assert proc.card_path.exists()
    with Image.open(proc.card_path) as card:
        assert card.size == (CARD_WIDTH, CARD_HEIGHT)
    assert 0.10 <= proc.fg_ratio_in_cutout <= 0.95


def test_transparent_png_input(tmp_path: Path) -> None:
    """Verify pre-masked transparent RGBA PNG preserves transparency."""
    rgba = Image.new("RGBA", (300, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.rounded_rectangle((70, 60, 230, 340), radius=20, fill=(35, 65, 130, 255))
    src = tmp_path / "already_cutout.png"
    rgba.save(src, format="PNG")

    proc = process_garment_image(src, tmp_path / "out", item_uid="png01")
    assert proc.color.color_family == "blue"
    assert 0.30 <= proc.fg_ratio_in_cutout <= 0.90


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        analyze_garment_image(tmp_path / "nonexistent.jpg", tmp_path)
