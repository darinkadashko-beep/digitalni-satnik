from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
SAMPLE_PHOTOS_DIR = BASE_DIR / "sample_photos"
DB_PATH = DATA_DIR / "wardrobe.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH.as_posix()}")
CV_MODEL_NAME = os.getenv("CV_MODEL_NAME", "patrickjohncyh/fashion-clip")
AUTO_SEED_DEMO = os.getenv("AUTO_SEED_DEMO", "1") != "0"
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "Praha")

CATEGORY_LABELS_CS: dict[str, str] = {
    "top": "Vrchní díl",
    "bottom": "Spodní díl",
    "outerwear": "Svrchní vrstva",
    "dress": "Šaty a overaly",
    "shoes": "Obuv",
    "accessory": "Doplňky",
}

SEASON_LABELS_CS: dict[str, str] = {
    "summer": "Léto",
    "spring_autumn": "Jaro / Podzim",
    "winter": "Zima",
    "all_season": "Celoroční",
}

STYLE_LABELS_CS: dict[str, str] = {
    "casual": "Každodenní",
    "streetwear": "Městský styl",
    "smart_casual": "Elegantní ležérní",
    "sport": "Sportovní / Domácí",
    "evening": "Večerní",
}

OCCASION_LABELS_CS: dict[str, str] = {
    "everyday": "Běžný den",
    "work": "Do práce / školy",
    "streetwear": "Do města (volný styl)",
    "sport": "Volný čas / pohodlí",
    "evening": "Večer / rande",
}

COLOR_FAMILY_LABELS_CS: dict[str, str] = {
    "neutral": "Neutrální",
    "blue": "Modrá a džínovina",
    "green": "Zelená a olivová",
    "red": "Červená a vínová",
    "warm": "Teplé tóny",
    "purple": "Fialová",
}
