from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["top", "bottom", "dress", "outerwear", "shoes", "accessory"]
Season = Literal["spring", "summer", "fall", "winter"]

# Saved-outfit buckets. Bands use the feels-like temperature in °F.
TempBand = Literal["freezing", "cold", "mild", "warm", "hot"]
TEMP_BANDS: dict[str, str] = {
    "freezing": "below 40°F",
    "cold": "40-55°F",
    "mild": "55-70°F",
    "warm": "70-85°F",
    "hot": "85°F and above",
}
Occasion = Literal["work", "casual", "date", "gym", "formal"]
PRESET_OCCASIONS: tuple[str, ...] = ("work", "casual", "date", "gym", "formal")


class ItemTags(BaseModel):
    """What Claude extracts from one clothing photo."""

    category: Category
    subcategory: str = Field(description="e.g. t-shirt, jeans, sneakers, blazer")
    colors: list[str] = Field(description="Main colors, most dominant first")
    pattern: str = Field(description="e.g. solid, striped, plaid, floral, graphic")
    material: str = Field(description="Best guess, e.g. cotton, denim, wool, leather")
    warmth: int = Field(description="1 = very light/summer, 5 = heavy/winter")
    formality: int = Field(description="1 = gym/lounge, 3 = smart casual, 5 = black tie")
    seasons: list[Season]
    description: str = Field(description="One short sentence describing the item")


class ClothingItem(BaseModel):
    id: int
    image_url: str
    tags: ItemTags


class OutfitRequest(BaseModel):
    occasion: str
    city: str | None = None
    notes: str | None = None


class OutfitSuggestion(BaseModel):
    item_ids: list[int] = Field(description="IDs of closet items in this outfit")


class OutfitPlan(BaseModel):
    outfits: list[OutfitSuggestion]


class SavedBucket(BaseModel):
    temp_band: TempBand
    occasion: Occasion
    rainy: bool
    outfits: list[OutfitSuggestion]


class OutfitLibrary(BaseModel):
    buckets: list[SavedBucket]


class Weather(BaseModel):
    city: str
    unit: str
    current: float
    feels_like: float
    high: float
    low: float
    rain_chance: int
    wind: float
    summary: str
