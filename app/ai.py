"""Claude calls: tag a clothing photo, and build outfits from tags + weather."""

import base64
import json
from functools import lru_cache

import anthropic

from . import config
from .models import (
    PRESET_OCCASIONS,
    TEMP_BANDS,
    ClothingItem,
    ItemTags,
    OutfitLibrary,
    OutfitPlan,
    OutfitSuggestion,
    Weather,
)


class AIError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@lru_cache
def client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


def _parse(output_format, effort: str, max_tokens: int, system: str, content):
    try:
        response = client().messages.parse(
            model=config.MODEL,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": effort},
            output_format=output_format,
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError as e:
        raise AIError("Anthropic API key missing or invalid — set ANTHROPIC_API_KEY in .env", 500) from e
    except anthropic.RateLimitError as e:
        raise AIError("Rate limited by the Claude API — try again in a moment", 429) from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API error ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Couldn't reach the Claude API — check your connection") from e

    if response.stop_reason == "refusal":
        raise AIError("Claude declined this request", 422)
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise AIError("Claude's response was cut off or unreadable — try again")
    return response.parsed_output


TAG_SYSTEM = (
    "You catalog clothing for a personal wardrobe app. Look at the photo and describe the "
    "single main clothing item in it. Be accurate about colors and be practical about "
    "warmth (1-5) and formality (1-5)."
)


def tag_item(jpeg: bytes) -> ItemTags:
    tags: ItemTags = _parse(
        ItemTags,
        effort="low",
        max_tokens=4000,
        system=TAG_SYSTEM,
        content=[
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(jpeg).decode(),
                },
            },
            {"type": "text", "text": "Tag this clothing item."},
        ],
    )
    tags.warmth = min(5, max(1, tags.warmth))
    tags.formality = min(5, max(1, tags.formality))
    return tags


OUTFIT_SYSTEM = (
    "You are a practical personal stylist. Build outfits ONLY from the closet items given, "
    "referenced by their id. Each outfit needs a full look: a top + bottom or a dress, plus "
    "shoes and accessories if any are available; add outerwear when it's cold, windy or rainy, and "
    "accessories when they help. Match warmth to the feels-like temperature and formality "
    "to the occasion, and pick colors that go together. Never reuse the exact same outfit. "
)


def _closet_json(items: list[ClothingItem]) -> str:
    return json.dumps([{"id": i.id, **i.tags.model_dump()} for i in items])


def _clean(ids: list[int], valid: set[int]) -> list[int]:
    """Never trust model-produced IDs: keep only real closet items, no duplicates."""
    return list(dict.fromkeys(i for i in ids if i in valid))


def suggest_outfits(
    items: list[ClothingItem],
    weather: Weather | None,
    occasion: str,
    notes: str | None,
    recent_wears: list[list[int]] | None = None,
) -> list[OutfitSuggestion]:
    if weather:
        w = weather
        weather_text = (
            f"{w.city}: now {w.current:.0f}{w.unit} (feels like {w.feels_like:.0f}{w.unit}), "
            f"high {w.high:.0f}{w.unit}, low {w.low:.0f}{w.unit}, {w.summary}, "
            f"{w.rain_chance}% chance of rain, wind {w.wind:.0f}."
        )
    else:
        weather_text = "Unknown — suggest versatile layers."

    wear_text = (
        f"Recently worn outfits (avoid repeating these): {json.dumps(recent_wears)}\n"
        if recent_wears
        else ""
    )
    prompt = (
        f"Closet:\n{_closet_json(items)}\n\n"
        f"Weather today: {weather_text}\n"
        f"Where I'm going: {occasion}\n"
        + (f"Extra notes: {notes}\n" if notes else "")
        + wear_text
        + "\nSuggest 3 different outfits."
    )
    plan: OutfitPlan = _parse(
        OutfitPlan, effort="low", max_tokens=4000, system=OUTFIT_SYSTEM, content=prompt
    )

    valid = {i.id for i in items}
    cleaned = []
    for o in plan.outfits:
        o.item_ids = _clean(o.item_ids, valid)
        if o.item_ids:
            cleaned.append(o)
    return cleaned


def generate_library(items: list[ClothingItem]) -> list[tuple[str, str, bool, list[int]]]:
    """One call: 3 outfits for every (temp band x preset occasion x rainy) bucket."""
    bands = "\n".join(f"- {name}: feels like {rng}" for name, rng in TEMP_BANDS.items())
    prompt = (
        f"Closet:\n{_closet_json(items)}\n\n"
        f"Temperature bands:\n{bands}\n"
        f"Occasions: {', '.join(PRESET_OCCASIONS)}\n"
        "Rainy: true or false (rainy means wet weather: prefer outerwear and shoes that handle rain).\n\n"
        f"Return one bucket for every combination of band x occasion x rainy "
        f"({len(TEMP_BANDS) * len(PRESET_OCCASIONS) * 2} buckets), each with 3 different outfits. "
        "If the closet can't make 3 distinct outfits for a bucket, return as many as it can."
    )
    library: OutfitLibrary = _parse(
        OutfitLibrary, effort="medium", max_tokens=16000, system=OUTFIT_SYSTEM, content=prompt
    )

    valid = {i.id for i in items}
    rows, seen = [], set()
    for b in library.buckets:
        key = (b.temp_band, b.occasion, b.rainy)
        if key in seen:  # ignore duplicate buckets
            continue
        seen.add(key)
        for o in b.outfits:
            ids = _clean(o.item_ids, valid)
            if len(ids) >= 2:
                rows.append((*key, ids))
    return rows
