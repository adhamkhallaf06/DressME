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


def test_password_gate(monkeypatch):
    import base64
    from fastapi.testclient import TestClient
    from app import config
    from app.main import app

    c = TestClient(app)
    monkeypatch.setattr(config, "PASSWORD", "")
    assert c.get("/api/config").status_code == 200

    monkeypatch.setattr(config, "PASSWORD", "s3cret")
    r = c.get("/api/config")
    assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
    bad = base64.b64encode(b"me:nope").decode()
    assert c.get("/api/config", headers={"Authorization": f"Basic {bad}"}).status_code == 401
    good = base64.b64encode(b"anyone:s3cret").decode()
    assert c.get("/api/config", headers={"Authorization": f"Basic {good}"}).status_code == 200
    assert c.get("/static/app.js", headers={"Authorization": f"Basic {good}"}).status_code == 200


def test_place_on_white_centers_piece():
    from PIL import Image, ImageDraw
    cut = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    ImageDraw.Draw(cut).rectangle([50, 40, 149, 239], fill=(200, 30, 30, 255))  # 100x200 piece
    out = images.place_on_white(cut)
    assert out.mode == "RGB" and out.width == out.height
    assert out.getpixel((2, 2)) == (255, 255, 255)
    assert out.getpixel((out.width // 2, out.height // 2)) == (200, 30, 30)


def test_place_on_white_nothing_found():
    from PIL import Image
    assert images.place_on_white(Image.new("RGBA", (100, 100), (0, 0, 0, 0))) is None


def test_white_background_falls_back_on_error(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REMOVE_BG", True)
    monkeypatch.setattr(images, "_cutout", lambda img: (_ for _ in ()).throw(RuntimeError("boom")))
    jpeg = images.normalize(make_jpeg())
    assert images.white_background(jpeg) == jpeg


def test_white_background_off(monkeypatch):
    from app import config
    monkeypatch.setattr(config, "REMOVE_BG", False)
    jpeg = images.normalize(make_jpeg())
    assert images.white_background(jpeg) == jpeg


def test_laundry_excludes_item_from_outfits(monkeypatch):
    top = db.add_item("a.jpg", tags())
    bottom = db.add_item("b.jpg", tags("bottom", "jeans"))
    r = client.patch(f"/api/items/{top.id}/laundry", json={"in_laundry": True})
    assert r.status_code == 200
    assert r.json()["in_laundry"] is True
    # Only 1 available item left -> 400
    assert client.post("/api/outfits", json={"occasion": "work"}).status_code == 400


def test_favorites_and_wear_roundtrip(monkeypatch):
    top = db.add_item("a.jpg", tags())
    bottom = db.add_item("b.jpg", tags("bottom", "jeans"))
    r = client.post("/api/favorites", json={"item_ids": [top.id, bottom.id], "occasion": "work", "note": "sharp"})
    assert r.status_code == 200
    fav_id = r.json()["id"]
    favs = client.get("/api/favorites").json()
    assert len(favs) == 1 and favs[0]["note"] == "sharp"
    assert client.delete(f"/api/favorites/{fav_id}").status_code == 200
    assert client.get("/api/favorites").json() == []

    assert client.post("/api/wear", json={"item_ids": [top.id, bottom.id]}).status_code == 200
    assert db.recent_wears() == [[top.id, bottom.id]]


def test_refresh_bypasses_saved_outfits(monkeypatch):
    top = db.add_item("a.jpg", tags())
    bottom = db.add_item("b.jpg", tags("bottom", "jeans"))
    db.replace_outfits([("cold", "work", False, [top.id, bottom.id])])
    fake_w = Weather(city="Dallas, US", unit="°F", current=45, feels_like=45, high=50, low=40,
                     rain_chance=10, wind=5, summary="clear")
    monkeypatch.setattr(weather, "get_weather", lambda city: fake_w)
    monkeypatch.setattr(ai, "_parse", lambda *a, **k: OutfitPlan(
        outfits=[OutfitSuggestion(item_ids=[bottom.id, top.id], note="Fresh pick")]
    ))
    r = client.post("/api/outfits", json={"occasion": "work", "city": "Dallas", "refresh": True})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "live"
    assert body["outfits"][0]["note"] == "Fresh pick"


def test_revert_bg_and_replace_photo(monkeypatch):
    monkeypatch.setattr(ai, "tag_item", lambda jpeg: tags())
    norm = images.normalize(make_jpeg())
    monkeypatch.setattr(images, "white_background", lambda raw: b"cleaned-" + raw[:10])
    r = client.post("/api/items", files=[("files", ("shirt.png", make_jpeg(), "image/png"))])
    assert r.status_code == 200
    item = r.json()["added"][0]
    assert item["has_original"] is True

    rev = client.post(f"/api/items/{item['id']}/revert-bg")
    assert rev.status_code == 200
    assert rev.json()["has_original"] is False
    assert rev.json()["image_url"] != item["image_url"]

    rep = client.post(f"/api/items/{item['id']}/photo", files={"file": ("new.png", make_jpeg(), "image/png")})
    assert rep.status_code == 200
    assert rep.json()["image_url"] != rev.json()["image_url"]


def test_export_backup():
    db.add_item("a.jpg", tags())
    r = client.get("/api/export")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
