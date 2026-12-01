from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

CategoryKey = Literal["top", "bottom", "outerwear", "dress", "shoes", "accessory"]
SeasonKey = Literal["summer", "spring_autumn", "winter", "all_season"]
StyleKey = Literal["casual", "streetwear", "smart_casual", "sport", "evening"]
OccasionKey = Literal["everyday", "work", "streetwear", "sport", "evening"]
ColorFamilyKey = Literal["neutral", "blue", "green", "red", "warm", "purple"]


class PredictionCandidate(BaseModel):
    label: str
    category: CategoryKey
    score: float = Field(..., ge=0.0, le=1.0)


class CVAnalysisResult(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    suggested_name: str
    category: CategoryKey
    subcategory: str
    season: SeasonKey
    warmth_level: int = Field(..., ge=1, le=5)
    style: StyleKey
    color_name: str
    color_hex: str
    color_family: ColorFamilyKey
    weather_tags: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    top_predictions: list[PredictionCandidate] = Field(default_factory=list)
    original_filename: str
    processed_filename: str
    thumb_filename: str
    model_used: str = "patrickjohncyh/fashion-clip"


class GarmentBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: CategoryKey
    subcategory: str = Field(..., min_length=1, max_length=80)
    season: SeasonKey = "all_season"
    warmth_level: int = Field(3, ge=1, le=5)
    style: StyleKey = "casual"
    color_name: str = "Neutrální"
    color_hex: str = "#888888"
    color_family: ColorFamilyKey = "neutral"
    weather_tags: list[str] = Field(default_factory=list)
    in_laundry: bool = False
    is_favorite: bool = False
    notes: str = ""


class GarmentUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    category: Optional[CategoryKey] = None
    subcategory: Optional[str] = Field(None, min_length=1, max_length=80)
    season: Optional[SeasonKey] = None
    warmth_level: Optional[int] = Field(None, ge=1, le=5)
    style: Optional[StyleKey] = None
    color_name: Optional[str] = None
    color_hex: Optional[str] = None
    color_family: Optional[ColorFamilyKey] = None
    weather_tags: Optional[list[str]] = None
    in_laundry: Optional[bool] = None
    is_favorite: Optional[bool] = None
    notes: Optional[str] = None


class GarmentRead(GarmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    image_url: str
    cutout_url: str
    thumb_url: str
    source_filename: str
    ai_confidence: float
    ai_top_predictions: list[PredictionCandidate] = Field(default_factory=list)
    ai_model: str
    times_worn: int = 0
    created_at: datetime


class WardrobeStats(BaseModel):
    total: int
    available: int
    in_laundry: int
    favorites: int
    by_category: dict[str, int] = Field(default_factory=dict)
    by_season: dict[str, int] = Field(default_factory=dict)


class WardrobeListResponse(BaseModel):
    items: list[GarmentRead]
    total: int
    stats: WardrobeStats


class UploadErrorItem(BaseModel):
    filename: str
    error: str


class UploadBatchResponse(BaseModel):
    items: list[GarmentRead]
    skipped: int = 0
    errors: list[UploadErrorItem] = Field(default_factory=list)
    processing_ms: int = 0


class CityOption(BaseModel):
    name: str
    country: str
    admin1: str = ""
    latitude: float
    longitude: float
    display_name: str


class WeatherHourlyPoint(BaseModel):
    time: str
    temp_c: float
    precipitation_prob: int
    condition_icon: str


class WeatherPreset(BaseModel):
    id: str
    label: str
    description: str
    temp_c: float
    condition_icon: str


class WeatherReport(BaseModel):
    city: str
    country: str = ""
    latitude: float
    longitude: float
    is_simulated: bool = False
    preset_id: Optional[str] = None
    day_offset: int = 0
    day_label: str = "Dnes"
    temperature_c: float
    apparent_temp_c: float
    temp_min_c: float
    temp_max_c: float
    precipitation_prob: int
    precipitation_mm: float
    wind_speed_kmh: float
    weather_code: int
    condition_label: str
    condition_icon: str
    layering_advice: str
    hourly: list[WeatherHourlyPoint] = Field(default_factory=list)
    fetched_at: datetime


class OutfitRecommendRequest(BaseModel):
    city: str = "Praha"
    lat: Optional[float] = None
    lon: Optional[float] = None
    preset: Optional[str] = None
    day_offset: int = Field(0, ge=0, le=1)
    occasion: OccasionKey = "everyday"
    locked_garment_ids: list[int] = Field(default_factory=list)
    exclude_garment_ids: list[int] = Field(default_factory=list)
    count: int = Field(3, ge=1, le=6)
    seed: Optional[int] = None


class OutfitSuggestion(BaseModel):
    id_hash: str
    title: str
    occasion: OccasionKey
    items: list[GarmentRead]
    score: int = Field(..., ge=0, le=100)
    weather_fit_score: int = Field(..., ge=0, le=100)
    color_harmony_score: int = Field(..., ge=0, le=100)
    style_score: int = Field(..., ge=0, le=100)
    reasoning: str
    tips: list[str] = Field(default_factory=list)
    missing_categories: list[str] = Field(default_factory=list)


class OutfitRecommendResponse(BaseModel):
    weather: WeatherReport
    outfits: list[OutfitSuggestion]
    wardrobe_warnings: list[str] = Field(default_factory=list)


class SavedOutfitCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    occasion: OccasionKey = "everyday"
    garment_ids: list[int] = Field(..., min_length=1)
    weather_summary: str = ""
    temperature_c: Optional[float] = None
    reasoning: str = ""
    notes: str = ""


class SavedOutfitRead(BaseModel):
    id: int
    title: str
    occasion: OccasionKey
    items: list[GarmentRead]
    weather_summary: str
    temperature_c: Optional[float]
    reasoning: str
    notes: str
    created_at: datetime


class HealthResponse(BaseModel):
    status: str
    wardrobe_count: int
    cv_model: str
    cv_device: str
    cv_ready: bool
