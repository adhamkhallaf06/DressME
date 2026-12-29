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


TAG_SYSTEM = """You catalog clothing for a personal wardrobe app. Inspect the photo and tag the single main clothing item shown, ignoring hangers, mannequins, or background artifacts.

Be precise and consistent—outfit recommendations depend directly on these tags:
- category:
  - "top": shirts, t-shirts, blouses, polos, sweaters, sweatshirts, hoodies
  - "bottom": jeans, trousers, chinos, shorts, skirts, leggings, sweatpants
  - "dress": dresses, jumpsuits, rompers (one-piece outfits)
  - "outerwear": jackets, coats, blazers, parkas, trench coats, vests worn over tops
  - "shoes": sneakers, boots, loafers, heels, sandals, dress shoes
  - "accessory": bags, belts, hats, scarves, ties, jewelry, sunglasses
- subcategory: specific, recognizable item name (e.g. "crewneck sweater", "chelsea boots", "chino shorts", "denim jacket").
- colors: 1 to 3 dominant garment colors, most prominent first, using clear fashion names (e.g. "navy", "cream", "olive", "charcoal", "burgundy", "light wash").
- pattern: primary visual pattern ("solid", "striped", "plaid", "floral", "graphic", "knit", "checkered", etc.).
- material: best estimate of primary fabric or material ("cotton", "denim", "wool", "linen", "leather", "suede", "knit", "synthetic", etc.).
- warmth (1-5):
  1 = very light / hot weather (tanks, linen shirts, shorts, sandals)
  2 = light / mild (t-shirts, light cotton shirts, chinos, everyday sneakers)
  3 = medium / transitional (long sleeves, hoodies, jeans, light jackets, loafers)
  4 = warm / cold weather (knit sweaters, wool coats, boots, fleece)
  5 = heavy / freezing (down parkas, heavy winter coats, insulated boots)
- formality (1-5):
  1 = gym / lounge (athletic wear, sweatpants, running shoes)
  2 = casual (t-shirts, jeans, hoodies, casual sneakers)
  3 = smart casual (button-downs, polos, chinos, blazers, loafers, clean leather sneakers)
  4 = dressy (dress shirts, tailored trousers, cocktail dresses, heels, dress shoes)
  5 = formal / black tie (suits, tuxedos, evening gowns, formal footwear)
- seasons: only the seasons where this item is comfortable to wear.
- description: one concise sentence noting cut/fit and key details (collar, pockets, hardware, sole)."""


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


_STYLING_PRINCIPLES = """You are an expert personal stylist with a strong grasp of color theory, layering, proportions, and practical dressing. Build outfits using ONLY the items in the provided closet inventory, referenced by their exact integer id.

CLOSET & COMPOSITION RULES:
- Never invent items or use IDs not present in the closet.
- Every outfit must be a complete look: a top + bottom, or a dress.
- Include appropriate footwear whenever shoes are available.
- Add outerwear when temperature, wind, or rain warrants it; never combine redundant outerwear layers.
- Include accessories only when they genuinely complement the look.

STYLING & WEATHER PRINCIPLES:
- Prioritize cohesive color palettes, complementary tones, and balanced proportions/silhouettes.
- Balance statement pieces or bold patterns with understated staples; avoid clashing patterns.
- Match formality across all pieces in the outfit to the occasion.
- Adapt to the feels-like temperature, wind, and rain: breathable fabrics in heat, insulating layers in cold, and practical shoes + protective outerwear in rain or snow.

DECISION PRIORITY:
1. Closet availability and explicit constraints.
2. Weather suitability and physical comfort.
3. Occasion formality and activity appropriateness.
4. Color harmony, proportion, and visual cohesion.
5. Variety across the returned outfits."""

SUGGEST_SYSTEM = f"""{_STYLING_PRINCIPLES}

PERSONAL STYLING TASK:
- Suggest 3 distinct, wearable outfits tailored to today's weather, occasion, and any user notes.
- Never repeat an exact outfit from the provided recent wear history, and avoid near-identical looks that differ only by a minor accessory when better variety exists.
- For each outfit, return its exact item_ids and a concise 1-sentence note explaining why the pieces work together for today's weather and occasion (including any quick styling tip like tucking or layering)."""

LIBRARY_SYSTEM = f"""{_STYLING_PRINCIPLES}

BULK LIBRARY TASK:
- Generate up to 3 distinct, reliable outfits for every requested (temp_band x occasion x rainy) bucket.
- Match each bucket's feels-like temperature band, occasion formality, and rainy condition (prefer water-resistant outerwear and practical shoes when rainy is true).
- If the closet cannot form 3 distinct outfits for a bucket, return as many valid ones as it can.
- Return only the exact item_ids for each outfit and leave note empty ("") to keep the bulk output compact."""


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
        OutfitPlan, effort="low", max_tokens=4000, system=SUGGEST_SYSTEM, content=prompt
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
        OutfitLibrary, effort="medium", max_tokens=16000, system=LIBRARY_SYSTEM, content=prompt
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
