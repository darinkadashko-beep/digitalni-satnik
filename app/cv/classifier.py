from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Dict, List, Tuple

import numpy as np
import torch
from PIL import Image, ImageOps
from transformers import CLIPModel, CLIPProcessor

from app.config import CV_MODEL_NAME
from app.schemas import CategoryKey, PredictionCandidate, SeasonKey, StyleKey


@dataclass(frozen=True)
class SubcategorySpec:
    subcategory: str
    category: CategoryKey
    gender: str  # "m" | "f" | "n" | "p"
    default_warmth: int
    warmth_range: Tuple[int, int]
    default_season: SeasonKey
    default_style: StyleKey
    base_weather_tags: Tuple[str, ...]
    prompts: Tuple[str, ...]


# Comprehensive fashion taxonomy matching Czech wardrobe semantics
TAXONOMY: Tuple[SubcategorySpec, ...] = (
    # --- TOP ---
    SubcategorySpec(
        subcategory="Tričko",
        category="top",
        gender="n",
        default_warmth=2,
        warmth_range=(1, 2),
        default_season="all_season",
        default_style="casual",
        base_weather_tags=("breathable", "layerable"),
        prompts=(
            "a flat lay product photo of a basic short sleeve crewneck t-shirt",
            "a fitted short sleeve cotton tee shirt with round neckline and no collar",
            "a plain casual short sleeve jersey t-shirt",
            "a women or men everyday short sleeve cotton tee",
        ),
    ),
    SubcategorySpec(
        subcategory="Polo tričko",
        category="top",
        gender="n",
        default_warmth=2,
        warmth_range=(2, 2),
        default_season="summer",
        default_style="smart_casual",
        base_weather_tags=("breathable", "layerable"),
        prompts=(
            "a flat lay product photo of a short sleeve polo shirt with fold-over collar and buttons",
            "a cotton pique collared polo t-shirt with buttoned placket",
            "a preppy short sleeve polo top with collar",
            "a classic collared polo tee shirt",
        ),
    ),
    SubcategorySpec(
        subcategory="Tílko",
        category="top",
        gender="n",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="casual",
        base_weather_tags=("breathable", "layerable"),
        prompts=(
            "a flat lay product photo of a sleeveless camisole tank top with spaghetti straps",
            "a full-length sleeveless halter neck ribbed tank top with side lacing",
            "a summer sleeveless singlet cami vest top",
            "a fitted sleeveless women halter or strap tank top",
        ),
    ),
    SubcategorySpec(
        subcategory="Crop top",
        category="top",
        gender="m",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="evening",
        base_weather_tags=("breathable", "layerable"),
        prompts=(
            "a flat lay product photo of a very short strapless cropped denim bustier corset top",
            "a mini cropped bandeau tube top with front buttons and no straps",
            "an ultra-short midriff-baring strapless cropped fashion top",
            "a tiny cropped strapless bustier tube top",
        ),
    ),
    SubcategorySpec(
        subcategory="Tričko s dlouhým rukávem",
        category="top",
        gender="n",
        default_warmth=3,
        warmth_range=(2, 3),
        default_season="spring_autumn",
        default_style="casual",
        base_weather_tags=("layerable",),
        prompts=(
            "a flat lay product photo of a thin cotton long sleeve t-shirt",
            "a lightweight jersey long sleeve graphic tee shirt",
            "a casual raglan baseball long sleeve printed t-shirt",
            "a thin cotton long sleeve pullover top tee",
        ),
    ),
    SubcategorySpec(
        subcategory="Svetr",
        category="top",
        gender="m",
        default_warmth=4,
        warmth_range=(4, 4),
        default_season="winter",
        default_style="casual",
        base_weather_tags=("wind_ok", "layerable"),
        prompts=(
            "a flat lay product photo of a cozy chunky knitted wool sweater pullover",
            "a warm textured knit ribbed crewneck jumper sweater",
            "a soft fuzzy knitted winter sweater",
            "a thick wool or mohair knit pullover sweater",
        ),
    ),
    SubcategorySpec(
        subcategory="Mikina",
        category="top",
        gender="f",
        default_warmth=4,
        warmth_range=(3, 4),
        default_season="spring_autumn",
        default_style="streetwear",
        base_weather_tags=("wind_ok", "layerable"),
        prompts=(
            "a flat lay product photo of a heavy fleece hoodie sweatshirt with hood",
            "a thick cotton streetwear pullover sweatshirt with ribbed cuffs",
            "an oversized athletic fleece crewneck sweatshirt",
            "a casual zip-up or pullover fleece hoodie",
        ),
    ),
    SubcategorySpec(
        subcategory="Košile",
        category="top",
        gender="f",
        default_warmth=2,
        warmth_range=(2, 3),
        default_season="all_season",
        default_style="smart_casual",
        base_weather_tags=("breathable", "layerable"),
        prompts=(
            "a flat lay product photo of a woven button-down collared dress shirt",
            "a long sleeve button-up oxford or cotton blouse shirt",
            "a structured collared shirt with full front button closure",
            "a smart casual button-front dress shirt",
        ),
    ),
    # --- BOTTOM ---
    SubcategorySpec(
        subcategory="Džíny",
        category="bottom",
        gender="p",
        default_warmth=3,
        warmth_range=(3, 3),
        default_season="all_season",
        default_style="casual",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of denim jeans with front fly zipper and belt loops",
            "a pair of flared bootcut or wide leg blue or black denim jeans",
            "a pair of washed distressed cotton denim jeans trousers",
            "straight leg or baggy five-pocket denim jeans pants",
        ),
    ),
    SubcategorySpec(
        subcategory="Tepláky",
        category="bottom",
        gender="p",
        default_warmth=3,
        warmth_range=(3, 4),
        default_season="all_season",
        default_style="sport",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of soft cotton fleece sweatpants joggers with elastic waistband",
            "a pair of baggy grey or black jersey track pants sweatpants with drawstring",
            "wide leg streetwear fleece sweatpants with graphic print",
            "comfortable thick cotton loungewear sweatpants joggers",
        ),
    ),
    SubcategorySpec(
        subcategory="Plátěné kalhoty",
        category="bottom",
        gender="p",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of lightweight white or beige wide leg linen drawstring pants",
            "a pair of crinkled breezy summer woven linen cotton lounge trousers",
            "thin relaxed flowy linen wide leg beach pants",
            "lightweight airy cotton gauze or linen casual trousers",
        ),
    ),
    SubcategorySpec(
        subcategory="Kalhoty",
        category="bottom",
        gender="p",
        default_warmth=2,
        warmth_range=(2, 3),
        default_season="all_season",
        default_style="smart_casual",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of tailored dress slacks chino trousers",
            "a pair of formal woven straight leg suit trousers with pleats",
            "smart casual structured twill chino pants",
            "tailored office dress pants",
        ),
    ),
    SubcategorySpec(
        subcategory="Legíny",
        category="bottom",
        gender="p",
        default_warmth=2,
        warmth_range=(2, 3),
        default_season="all_season",
        default_style="sport",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of tight form-fitting athletic leggings yoga pants",
            "a pair of skinny high waisted black stretch spandex leggings tights",
            "slim elastic workout gym running leggings",
            "tight stretchy fitted jersey leggings",
        ),
    ),
    SubcategorySpec(
        subcategory="Kraťasy",
        category="bottom",
        gender="p",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of short summer denim or cotton shorts",
            "a pair of casual above-knee athletic or chino shorts",
            "short leg summer bermuda or running shorts",
            "women or men casual short pants",
        ),
    ),
    SubcategorySpec(
        subcategory="Sukně",
        category="bottom",
        gender="f",
        default_warmth=1,
        warmth_range=(1, 2),
        default_season="summer",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of a women mini midi or maxi skirt",
            "a pleated denim or cotton A-line skirt",
            "a short or long casual fashion skirt",
            "a women flared or pencil skirt",
        ),
    ),
    # --- OUTERWEAR ---
    SubcategorySpec(
        subcategory="Zimní bunda",
        category="outerwear",
        gender="f",
        default_warmth=5,
        warmth_range=(5, 5),
        default_season="winter",
        default_style="casual",
        base_weather_tags=("rain_ok", "wind_ok"),
        prompts=(
            "a flat lay product photo of a warm insulated winter parka jacket with fur hood or fur collar",
            "a quilted padded winter jacket coat with faux fur trim collar",
            "a heavy down puffer winter jacket",
            "a thick warm hooded winter parka jacket",
        ),
    ),
    SubcategorySpec(
        subcategory="Kožená bunda",
        category="outerwear",
        gender="f",
        default_warmth=4,
        warmth_range=(4, 4),
        default_season="spring_autumn",
        default_style="streetwear",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of a glossy leather biker moto jacket with metal zippers",
            "a fitted black or dark brown genuine or faux leather motorcycle jacket",
            "a zip-up leather bomber or rider jacket",
            "a shiny smooth leather outerwear jacket",
        ),
    ),
    SubcategorySpec(
        subcategory="Bomber bunda",
        category="outerwear",
        gender="f",
        default_warmth=4,
        warmth_range=(4, 5),
        default_season="spring_autumn",
        default_style="streetwear",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of a zip-up flight bomber jacket with ribbed knit collar cuffs and hem",
            "a plush faux fur shearling teddy fleece zip bomber jacket",
            "a cropped padded blouson bomber jacket",
            "a casual short zip-front bomber jacket",
        ),
    ),
    SubcategorySpec(
        subcategory="Přechodová bunda",
        category="outerwear",
        gender="f",
        default_warmth=3,
        warmth_range=(3, 4),
        default_season="spring_autumn",
        default_style="casual",
        base_weather_tags=("rain_ok", "wind_ok"),
        prompts=(
            "a flat lay product photo of a lightweight spring windbreaker or rain shell jacket",
            "a casual unlined denim trucker or cotton utility field jacket",
            "a thin transitional autumn canvas zip jacket",
            "a light hooded windproof outdoor jacket",
        ),
    ),
    SubcategorySpec(
        subcategory="Kabát",
        category="outerwear",
        gender="m",
        default_warmth=4,
        warmth_range=(4, 5),
        default_season="winter",
        default_style="smart_casual",
        base_weather_tags=("rain_ok", "wind_ok"),
        prompts=(
            "a flat lay product photo of a long knee-length wool overcoat or trench coat",
            "a long belted double-breasted classic trench coat",
            "a formal long tailored winter wool coat",
            "a long silhouette outerwear coat",
        ),
    ),
    SubcategorySpec(
        subcategory="Sako",
        category="outerwear",
        gender="n",
        default_warmth=3,
        warmth_range=(3, 3),
        default_season="spring_autumn",
        default_style="smart_casual",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a flat lay product photo of a tailored structured suit blazer jacket with notched lapels",
            "a formal smart casual office blazer jacket with buttons",
            "a single or double breasted tailored wool blazer",
            "a structured suit jacket blazer",
        ),
    ),
    # --- DRESS ---
    SubcategorySpec(
        subcategory="Šaty",
        category="dress",
        gender="p",
        default_warmth=2,
        warmth_range=(1, 3),
        default_season="summer",
        default_style="evening",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of a one-piece women dress",
            "a casual summer sundress or cocktail evening dress",
            "a sleeveless or sleeved mini midi or maxi dress",
            "a feminine fashion dress",
        ),
    ),
    SubcategorySpec(
        subcategory="Overal",
        category="dress",
        gender="m",
        default_warmth=2,
        warmth_range=(1, 3),
        default_season="spring_autumn",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a flat lay product photo of a one-piece jumpsuit romper overalls",
            "a full length boiler suit or denim dungarees jumpsuit",
            "a sleeveless or sleeved one-piece jumpsuit with pant legs",
        ),
    ),
    # --- SHOES ---
    SubcategorySpec(
        subcategory="Tenisky",
        category="shoes",
        gender="p",
        default_warmth=2,
        warmth_range=(2, 3),
        default_season="all_season",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a product photo of athletic sneakers trainers running shoes",
            "a pair of casual lace-up low-top or high-top sneakers",
            "sporty rubber-sole canvas or leather sneakers",
        ),
    ),
    SubcategorySpec(
        subcategory="Kotníkové boty",
        category="shoes",
        gender="p",
        default_warmth=4,
        warmth_range=(3, 4),
        default_season="spring_autumn",
        default_style="smart_casual",
        base_weather_tags=("rain_ok", "wind_ok"),
        prompts=(
            "a product photo of leather ankle boots chelsea boots combat boots",
            "a pair of short ankle-high lace-up or pull-on leather boots",
            "autumn leather ankle booties",
        ),
    ),
    SubcategorySpec(
        subcategory="Kozačky",
        category="shoes",
        gender="p",
        default_warmth=5,
        warmth_range=(4, 5),
        default_season="winter",
        default_style="smart_casual",
        base_weather_tags=("rain_ok", "wind_ok"),
        prompts=(
            "a product photo of tall knee-high leather winter boots",
            "a pair of high-shaft women tall riding or heeled boots",
            "long winter snow or leather tall boots",
        ),
    ),
    SubcategorySpec(
        subcategory="Sandály",
        category="shoes",
        gender="p",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="casual",
        base_weather_tags=("breathable",),
        prompts=(
            "a product photo of open-toe summer sandals flip flops or slides",
            "a pair of strappy flat or heeled summer sandals",
            "open breathable beach sandals",
        ),
    ),
    # --- ACCESSORY ---
    SubcategorySpec(
        subcategory="Čepice",
        category="accessory",
        gender="f",
        default_warmth=4,
        warmth_range=(2, 5),
        default_season="winter",
        default_style="casual",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a product photo of a knitted winter beanie hat or baseball cap",
            "a headwear cap bucket hat or warm wool beanie",
            "a fashion hat headwear accessory",
        ),
    ),
    SubcategorySpec(
        subcategory="Šála",
        category="accessory",
        gender="f",
        default_warmth=5,
        warmth_range=(4, 5),
        default_season="winter",
        default_style="casual",
        base_weather_tags=("wind_ok",),
        prompts=(
            "a product photo of a warm knitted wool or cashmere neck scarf",
            "a folded fringed winter wrap shawl scarf",
            "a long cozy fabric winter scarf",
        ),
    ),
    SubcategorySpec(
        subcategory="Kabelka",
        category="accessory",
        gender="f",
        default_warmth=2,
        warmth_range=(2, 2),
        default_season="all_season",
        default_style="smart_casual",
        base_weather_tags=(),
        prompts=(
            "a product photo of a leather handbag tote bag shoulder bag or backpack",
            "a women purse crossbody bag or clutch handbag",
            "a fashion carry bag accessory",
        ),
    ),
    SubcategorySpec(
        subcategory="Brýle",
        category="accessory",
        gender="p",
        default_warmth=1,
        warmth_range=(1, 1),
        default_season="summer",
        default_style="casual",
        base_weather_tags=(),
        prompts=(
            "a product photo of dark sunglasses eyewear frames",
            "a pair of stylish acetate or metal sunglasses",
            "protective sun glasses eyewear accessory",
        ),
    ),
)

# Zero-shot style prompts
STYLE_PROMPTS: Dict[StyleKey, Tuple[str, ...]] = {
    "casual": (
        "everyday classic casual basic wardrobe clothing",
        "relaxed simple daily casual wear",
    ),
    "streetwear": (
        "edgy urban streetwear Y2K baggy graphic or leather fashion clothing",
        "trendy oversized hip-hop skate streetwear piece",
    ),
    "smart_casual": (
        "neat polished smart casual preppy office collared or tailored clothing",
        "clean minimalist smart casual fashion",
    ),
    "sport": (
        "athletic sporty gym workout yoga or cozy home loungewear clothing",
        "comfortable activewear sportswear jersey or leggings",
    ),
    "evening": (
        "trendy going-out party night-out sexy corset halter cami or evening fashion",
        "stylish date night clubwear evening top or dress",
    ),
}

# Zero-shot fabric/warmth cue prompts (used to refine warmth within subcategory range)
WARMTH_PROMPTS: Tuple[Tuple[int, Tuple[str, ...]], ...] = (
    (1, ("very thin airy summer fabric sleeveless or lightweight sheer linen",)),
    (2, ("lightweight smooth cotton jersey or thin spring summer fabric",)),
    (3, ("medium weight sturdy denim cotton fleece or everyday long sleeve fabric",)),
    (4, ("warm thick chunky knit wool leather or lined autumn outerwear",)),
    (5, ("very heavy plush faux fur shearling padded down insulated winter outerwear",)),
)

# Zero-shot season prompts
SEASON_PROMPTS: Dict[SeasonKey, Tuple[str, ...]] = {
    "summer": ("hot summer beach warm weather light clothing",),
    "spring_autumn": ("transitional spring and autumn cool weather layering clothing",),
    "winter": ("cold freezing winter snow heavy insulated warm clothing",),
    "all_season": ("versatile year-round all-season everyday staple clothing",),
}

# Czech adjective inflections: (masculine, feminine, neuter, plural)
CZECH_COLOR_FORMS: Dict[str, Tuple[str, str, str, str]] = {
    "Černá": ("Černý", "Černá", "Černé", "Černé"),
    "Tmavě šedá": ("Tmavě šedý", "Tmavě šedá", "Tmavě šedé", "Tmavě šedé"),
    "Šedá": ("Šedý", "Šedá", "Šedé", "Šedé"),
    "Bílá": ("Bílý", "Bílá", "Bílé", "Bílé"),
    "Krémová": ("Krémový", "Krémová", "Krémové", "Krémové"),
    "Béžová": ("Béžový", "Béžová", "Béžové", "Béžové"),
    "Hnědá": ("Hnědý", "Hnědá", "Hnědé", "Hnědé"),
    "Tmavě hnědá": ("Tmavě hnědý", "Tmavě hnědá", "Tmavě hnědé", "Tmavě hnědé"),
    "Olivová": ("Olivový", "Olivová", "Olivové", "Olivové"),
    "Zelená": ("Zelený", "Zelená", "Zelené", "Zelené"),
    "Světle modrá": ("Světle modrý", "Světle modrá", "Světle modré", "Světle modré"),
    "Modrá": ("Modrý", "Modrá", "Modré", "Modré"),
    "Tmavě modrá": ("Tmavě modrý", "Tmavě modrá", "Tmavě modré", "Tmavě modré"),
    "Vínová": ("Vínový", "Vínová", "Vínové", "Vínové"),
    "Červená": ("Červený", "Červená", "Červené", "Červené"),
    "Růžová": ("Růžový", "Růžová", "Růžové", "Růžové"),
    "Žlutá": ("Žlutý", "Žlutá", "Žluté", "Žluté"),
    "Oranžová": ("Oranžový", "Oranžová", "Oranžové", "Oranžové"),
    "Fialová": ("Fialový", "Fialová", "Fialové", "Fialové"),
    "Neutrální": ("Neutrální", "Neutrální", "Neutrální", "Neutrální"),
}

GENDER_INDEX = {"m": 0, "f": 1, "n": 2, "p": 3}


def format_czech_garment_name(color_name: str, subcategory: str, gender: str) -> str:
    """Build a natural Czech garment name with grammatical gender agreement."""
    forms = CZECH_COLOR_FORMS.get(color_name)
    if forms is None:
        adj = color_name.strip().capitalize() if color_name else ""
    else:
        adj = forms[GENDER_INDEX.get(gender, 0)]

    sub_lower = subcategory[0].lower() + subcategory[1:] if subcategory else ""
    if not adj:
        return subcategory
    return f"{adj} {sub_lower}"


@dataclass(frozen=True)
class ClassificationOutput:
    suggested_name: str
    category: CategoryKey
    subcategory: str
    season: SeasonKey
    warmth_level: int
    style: StyleKey
    weather_tags: List[str]
    confidence: float
    top_predictions: List[PredictionCandidate]
    model_used: str


class FashionClipClassifier:
    """Thread-safe singleton wrapper around patrickjohncyh/fashion-clip."""

    _instance: "FashionClipClassifier | None" = None
    _init_lock: Lock = Lock()

    def __new__(cls) -> "FashionClipClassifier":
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._setup_fields()
            return cls._instance

    def _setup_fields(self) -> None:
        self._model_name: str = CV_MODEL_NAME
        self._device: str = "cuda" if torch.cuda.is_available() else "cpu"
        self._model: CLIPModel | None = None
        self._processor: CLIPProcessor | None = None
        self._ready: bool = False
        self._load_lock: Lock = Lock()

        # Precomputed normalized text embeddings
        self._subcat_embeds: torch.Tensor | None = None
        self._style_keys: List[StyleKey] = list(STYLE_PROMPTS.keys())
        self._style_embeds: torch.Tensor | None = None
        self._warmth_levels: List[int] = [lvl for lvl, _ in WARMTH_PROMPTS]
        self._warmth_embeds: torch.Tensor | None = None
        self._season_keys: List[SeasonKey] = list(SEASON_PROMPTS.keys())
        self._season_embeds: torch.Tensor | None = None

    def get_device(self) -> str:
        return self._device

    def get_model_name(self) -> str:
        return self._model_name

    def is_ready(self) -> bool:
        return self._ready

    def _encode_prompt_groups(self, groups: List[Tuple[str, ...]]) -> torch.Tensor:
        """Encode lists of prompts and return L2-normalized mean embedding per group."""
        assert self._model is not None and self._processor is not None
        flat_prompts: List[str] = []
        group_slices: List[Tuple[int, int]] = []
        idx = 0
        for grp in groups:
            flat_prompts.extend(grp)
            group_slices.append((idx, idx + len(grp)))
            idx += len(grp)

        inputs = self._processor(
            text=flat_prompts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=77,
        )
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        with torch.no_grad():
            text_feats = self._model.get_text_features(**inputs)
            text_feats = text_feats / text_feats.norm(dim=-1, keepdim=True)

        pooled = []
        for start, end in group_slices:
            mean_vec = text_feats[start:end].mean(dim=0)
            mean_vec = mean_vec / mean_vec.norm(dim=-1, keepdim=True)
            pooled.append(mean_vec)
        return torch.stack(pooled, dim=0)

    def warmup(self) -> None:
        """Load CLIPModel + CLIPProcessor onto CUDA/CPU and cache all taxonomy text embeddings."""
        if self._ready:
            return
        with self._load_lock:
            if self._ready:
                return
            self._device = "cuda" if torch.cuda.is_available() else "cpu"
            self._processor = CLIPProcessor.from_pretrained(self._model_name)
            self._model = CLIPModel.from_pretrained(self._model_name)
            self._model.to(self._device)
            self._model.eval()

            self._subcat_embeds = self._encode_prompt_groups([spec.prompts for spec in TAXONOMY])
            self._style_embeds = self._encode_prompt_groups([STYLE_PROMPTS[k] for k in self._style_keys])
            self._warmth_embeds = self._encode_prompt_groups([p for _, p in WARMTH_PROMPTS])
            self._season_embeds = self._encode_prompt_groups([SEASON_PROMPTS[k] for k in self._season_keys])
            self._ready = True

    def _encode_image_tta(self, image: Image.Image) -> torch.Tensor:
        """Encode garment image with horizontal-flip test-time augmentation."""
        assert self._model is not None and self._processor is not None
        flipped = ImageOps.mirror(image)
        inputs = self._processor(images=[image, flipped], return_tensors="pt")
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        with torch.no_grad():
            feats = self._model.get_image_features(**inputs)
            feats = feats / feats.norm(dim=-1, keepdim=True)
            avg_feat = feats.mean(dim=0, keepdim=True)
            avg_feat = avg_feat / avg_feat.norm(dim=-1, keepdim=True)
        return avg_feat  # (1, D)

    @staticmethod
    def _softmax(logits: np.ndarray, temperature: float) -> np.ndarray:
        scaled = logits * temperature
        scaled = scaled - np.max(scaled)
        exps = np.exp(scaled)
        return exps / np.sum(exps)

    def classify(
        self,
        clip_image: Image.Image,
        color_name: str,
        color_family: str = "neutral",
    ) -> ClassificationOutput:
        """Run Fashion-CLIP zero-shot classification and synthesize structured Czech attributes."""
        if not self._ready:
            self.warmup()

        assert self._subcat_embeds is not None
        assert self._style_embeds is not None
        assert self._warmth_embeds is not None
        assert self._season_embeds is not None

        img_feat = self._encode_image_tta(clip_image)  # (1, D)

        # 1. Subcategory zero-shot scoring
        subcat_sims = (img_feat @ self._subcat_embeds.T).squeeze(0).detach().cpu().numpy()
        # Calibrated logit scale (~32) gives clean, informative confidence scores
        subcat_probs = self._softmax(subcat_sims, temperature=32.0)

        top_indices = np.argsort(subcat_probs)[::-1][:3]
        top_predictions: List[PredictionCandidate] = []
        for idx in top_indices:
            spec_i = TAXONOMY[int(idx)]
            prob_i = float(np.clip(subcat_probs[int(idx)], 0.0, 1.0))
            top_predictions.append(
                PredictionCandidate(
                    label=spec_i.subcategory,
                    category=spec_i.category,
                    score=round(prob_i, 4),
                )
            )

        best_spec = TAXONOMY[int(top_indices[0])]
        confidence = top_predictions[0].score

        # 2. Style classification (blend CLIP zero-shot with mild subcategory prior)
        style_sims = (img_feat @ self._style_embeds.T).squeeze(0).detach().cpu().numpy()
        style_probs = self._softmax(style_sims, temperature=22.0)
        style_prior = np.full(len(self._style_keys), 0.08, dtype=np.float32)
        default_style_idx = self._style_keys.index(best_spec.default_style)
        style_prior[default_style_idx] = 0.68
        blended_style = 0.62 * style_probs + 0.38 * style_prior
        style: StyleKey = self._style_keys[int(np.argmax(blended_style))]

        # 3. Warmth classification (CLIP fabric/insulation cue constrained to subcategory range)
        warmth_sims = (img_feat @ self._warmth_embeds.T).squeeze(0).detach().cpu().numpy()
        warmth_probs = self._softmax(warmth_sims, temperature=22.0)
        clip_expected_warmth = float(
            sum(lvl * p for lvl, p in zip(self._warmth_levels, warmth_probs))
        )
        lo_w, hi_w = best_spec.warmth_range
        blended_warmth = 0.55 * best_spec.default_warmth + 0.45 * clip_expected_warmth
        warmth_level = int(np.clip(round(blended_warmth), lo_w, hi_w))

        # Extra boost: if CLIP strongly detects fur/shearling/padded winter warmth on a bomber jacket
        if best_spec.subcategory == "Bomber bunda" and warmth_probs[4] > 0.38:
            warmth_level = 5

        # 4. Season classification (grounded in subcategory & warmth with CLIP refinement)
        season_sims = (img_feat @ self._season_embeds.T).squeeze(0).detach().cpu().numpy()
        season_probs = self._softmax(season_sims, temperature=20.0)
        season = self._resolve_season(best_spec, warmth_level, season_probs)

        # 5. Weather tags
        weather_tags = self._resolve_weather_tags(best_spec, warmth_level, color_name, color_family)

        # 6. Natural Czech suggested name
        suggested_name = format_czech_garment_name(
            color_name=color_name,
            subcategory=best_spec.subcategory,
            gender=best_spec.gender,
        )

        return ClassificationOutput(
            suggested_name=suggested_name,
            category=best_spec.category,
            subcategory=best_spec.subcategory,
            season=season,
            warmth_level=warmth_level,
            style=style,
            weather_tags=weather_tags,
            confidence=confidence,
            top_predictions=top_predictions,
            model_used=self._model_name,
        )

    def _resolve_season(
        self,
        spec: SubcategorySpec,
        warmth_level: int,
        season_probs: np.ndarray,
    ) -> SeasonKey:
        # Very light summer items or heavy winter outerwear have clear seasonal identity
        if spec.subcategory in ("Tílko", "Crop top", "Plátěné kalhoty", "Kraťasy", "Sandály", "Brýle"):
            return "summer"
        if spec.subcategory in ("Zimní bunda", "Kozačky", "Šála") or warmth_level >= 5:
            return "winter"
        if spec.subcategory == "Svetr" and warmth_level >= 4:
            return "winter"
        if spec.subcategory in ("Svetr", "Kabát"):
            return "winter" if season_probs[self._season_keys.index("winter")] >= 0.25 else "spring_autumn"
        if spec.subcategory in ("Džíny", "Legíny", "Tričko", "Tepláky", "Tenisky", "Kabelka", "Košile", "Kalhoty"):
            return "all_season"

        # Blend CLIP season cue with subcategory default
        prior = np.full(len(self._season_keys), 0.10, dtype=np.float32)
        prior[self._season_keys.index(spec.default_season)] = 0.70
        blended = 0.45 * season_probs + 0.55 * prior
        return self._season_keys[int(np.argmax(blended))]

    @staticmethod
    def _resolve_weather_tags(
        spec: SubcategorySpec,
        warmth_level: int,
        color_name: str,
        color_family: str,
    ) -> List[str]:
        tags = list(spec.base_weather_tags)
        dark_colors = {"Černá", "Tmavě šedá", "Tmavě modrá", "Tmavě hnědá", "Olivová", "Vínová"}

        # Dark denim / dark trousers tolerate light rain well
        if spec.subcategory in ("Džíny", "Kalhoty") and color_name in dark_colors:
            if "rain_ok" not in tags:
                tags.append("rain_ok")

        if warmth_level >= 4 and spec.category in ("outerwear", "top") and "wind_ok" not in tags:
            tags.append("wind_ok")

        if warmth_level <= 2 and spec.category in ("top", "bottom", "dress") and "breathable" not in tags:
            tags.append("breathable")

        # Keep deterministic canonical order
        canonical = ["rain_ok", "wind_ok", "breathable", "layerable"]
        return [t for t in canonical if t in tags]


# Module-level singleton convenience functions
def get_classifier() -> FashionClipClassifier:
    return FashionClipClassifier()


def warmup() -> None:
    get_classifier().warmup()


def is_ready() -> bool:
    return get_classifier().is_ready()


def get_device() -> str:
    return get_classifier().get_device()
