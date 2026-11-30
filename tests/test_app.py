import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import ai, config, db, images, weather
from app.main import app
from app.models import ItemTags, OutfitPlan, OutfitSuggestion, Weather

client = TestClient(app)


def make_jpeg(size=(2000, 1500), color="navy") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def tags(category="top", sub="t-shirt", warmth=2, formality=2) -> ItemTags:
    return ItemTags(
        category=category, subcategory=sub, colors=["navy"], pattern="solid",
        material="cotton", warmth=warmth, formality=formality,
        seasons=["spring", "summer"], description=f"A navy {sub}",
    )


@pytest.fixture(autouse=True)
def clean_db():
    config.DB_PATH.unlink(missing_ok=True)


def test_normalize_resizes_and_converts():
    out = images.normalize(make_jpeg())
    img = Image.open(io.BytesIO(out))
    assert img.format == "JPEG"
    assert max(img.size) == images.MAX_SIDE


def test_normalize_rejects_garbage():
    with pytest.raises(images.BadImage):
        images.normalize(b"not an image")


def test_db_roundtrip():
    item = db.add_item("x.jpg", tags())
    assert db.get_item(item.id).tags.subcategory == "t-shirt"
    db.update_tags(item.id, tags(sub="polo"))
    assert db.list_items()[0].tags.subcategory == "polo"
    assert db.delete_item(item.id) == "x.jpg"
    assert db.list_items() == []


def test_parse_forecast():
    data = {
        "current": {"temperature_2m": 41.2, "apparent_temperature": 35.0, "weather_code": 63, "wind_speed_10m": 12.0},
        "daily": {"temperature_2m_max": [45.0], "temperature_2m_min": [33.0], "precipitation_probability_max": [80]},
    }
    w = weather.parse_forecast("Chicago, US", "fahrenheit", data)
    assert (w.current, w.high, w.low, w.rain_chance, w.summary, w.unit) == (41.2, 45.0, 33.0, 80, "rain", "°F")


def test_upload_tags_and_stores(monkeypatch):
    monkeypatch.setattr(ai, "tag_item", lambda jpeg: tags(warmth=3))
    r = client.post("/api/items", files=[("files", ("shirt.png", make_jpeg(), "image/png"))])
    assert r.status_code == 200, r.text
    item = r.json()["added"][0]
    assert item["tags"]["warmth"] == 3
    assert client.get(item["image_url"]).status_code == 200


def test_upload_bad_file_returns_400(monkeypatch):
    monkeypatch.setattr(ai, "tag_item", lambda jpeg: tags())
    r = client.post("/api/items", files=[("files", ("x.txt", b"hello", "text/plain"))])
    assert r.status_code == 400


def test_suggest_outfits_drops_unknown_ids(monkeypatch):
    top = db.add_item("a.jpg", tags())
    bottom = db.add_item("b.jpg", tags("bottom", "jeans"))
    plan = OutfitPlan(outfits=[
        OutfitSuggestion(item_ids=[top.id, bottom.id, 999]),
        OutfitSuggestion(item_ids=[998, 999]),
    ])
    monkeypatch.setattr(ai, "_parse", lambda *a, **k: plan)
    result = ai.suggest_outfits(db.list_items(), None, "work", None)
    assert len(result) == 1
    assert result[0].item_ids == [top.id, bottom.id]


def test_outfits_endpoint(monkeypatch):
    top = db.add_item("a.jpg", tags())
    bottom = db.add_item("b.jpg", tags("bottom", "jeans"))
    fake_w = Weather(city="Paris, FR", unit="°C", current=8, feels_like=5, high=10, low=3,
                     rain_chance=60, wind=15, summary="rain")
    monkeypatch.setattr(weather, "get_weather", lambda city: fake_w)
    seen = {}

    def fake_parse(fmt, effort, max_tokens, system, content):
        seen["prompt"] = content
        return OutfitPlan(outfits=[OutfitSuggestion(item_ids=[top.id, bottom.id])])

    monkeypatch.setattr(ai, "_parse", fake_parse)
    r = client.post("/api/outfits", json={"occasion": "work", "city": "Paris"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["weather"]["city"] == "Paris, FR"
    assert [i["id"] for i in body["outfits"][0]["items"]] == [top.id, bottom.id]
    assert "feels like 5°C" in seen["prompt"] and "work" in seen["prompt"]


def test_outfits_needs_items():
    r = client.post("/api/outfits", json={"occasion": "work"})
    assert r.status_code == 400
