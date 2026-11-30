import pytest
from fastapi.testclient import TestClient

from app import ai, config, db, library, weather
from app.main import app
from app.models import ItemTags, OutfitLibrary, OutfitPlan, OutfitSuggestion, SavedBucket, Weather

client = TestClient(app)


def tags(category="top", sub="t-shirt") -> ItemTags:
    return ItemTags(category=category, subcategory=sub, colors=["navy"], pattern="solid",
                    material="cotton", warmth=2, formality=2, seasons=["summer"], description=sub)


def wx(feels=50.0, rain=10, summary="overcast", unit="°F") -> Weather:
    return Weather(city="Dallas, US", unit=unit, current=feels, feels_like=feels, high=feels,
                   low=feels, rain_chance=rain, wind=5, summary=summary)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    config.DB_PATH.unlink(missing_ok=True)
    calls = []
    monkeypatch.setattr(library, "request_regen", lambda: calls.append(1))
    return calls


@pytest.mark.parametrize("feels,band", [(30, "freezing"), (40, "cold"), (60, "mild"), (75, "warm"), (95, "hot")])
def test_temp_band(feels, band):
    assert weather.temp_band(wx(feels)) == band


def test_temp_band_celsius():
    assert weather.temp_band(wx(feels=30, unit="°C")) == "hot"  # 86°F


def test_is_rainy():
    assert weather.is_rainy(wx(rain=60))
    assert weather.is_rainy(wx(summary="light drizzle"))
    assert not weather.is_rainy(wx(rain=20, summary="clear"))


def _closet():
    return db.add_item("a.jpg", tags()), db.add_item("b.jpg", tags("bottom", "jeans"))


def test_regenerate_saves_clean_buckets(monkeypatch):
    top, bottom = _closet()
    lib = OutfitLibrary(buckets=[
        SavedBucket(temp_band="cold", occasion="work", rainy=False, outfits=[
            OutfitSuggestion(item_ids=[top.id, bottom.id]),
            OutfitSuggestion(item_ids=[top.id, 999]),  # invalid -> dropped (<2 real items)
        ]),
        SavedBucket(temp_band="cold", occasion="work", rainy=False, outfits=[  # duplicate bucket ignored
            OutfitSuggestion(item_ids=[bottom.id, top.id]),
        ]),
    ])
    monkeypatch.setattr(ai, "_parse", lambda *a, **k: lib)
    library.regenerate()
    assert db.find_outfits("cold", "work", False) == [[top.id, bottom.id]]
    assert db.count_outfits() == 1


def test_delete_prunes_saved_outfits(setup):
    top, bottom = _closet()
    db.replace_outfits([("cold", "work", False, [top.id, bottom.id])])
    assert client.delete(f"/api/items/{top.id}").status_code == 200
    assert db.count_outfits() == 0
    assert setup  # regen requested


def test_preset_uses_saved_without_calling_claude(monkeypatch):
    top, bottom = _closet()
    db.replace_outfits([("cold", "work", False, [top.id, bottom.id])])
    monkeypatch.setattr(weather, "get_weather", lambda city: wx(feels=45))
    monkeypatch.setattr(ai, "_parse", lambda *a, **k: pytest.fail("should not call Claude"))
    r = client.post("/api/outfits", json={"occasion": "Work", "city": "Dallas"}).json()
    assert r["source"] == "saved"
    assert [i["id"] for i in r["outfits"][0]["items"]] == [top.id, bottom.id]


@pytest.mark.parametrize("body", [
    {"occasion": "hiking", "city": "Dallas"},               # custom occasion
    {"occasion": "work", "city": "Dallas", "notes": "comfy"},  # has notes
    {"occasion": "gym", "city": "Dallas"},                  # bucket empty
])
def test_falls_back_to_live(monkeypatch, body):
    top, bottom = _closet()
    db.replace_outfits([("cold", "work", False, [top.id, bottom.id])])
    monkeypatch.setattr(weather, "get_weather", lambda city: wx(feels=45))
    monkeypatch.setattr(ai, "_parse", lambda *a, **k: OutfitPlan(outfits=[OutfitSuggestion(item_ids=[bottom.id, top.id])]))
    r = client.post("/api/outfits", json=body).json()
    assert r["source"] == "live"
    assert [i["id"] for i in r["outfits"][0]["items"]] == [bottom.id, top.id]


def test_worker_coalesces_requests(monkeypatch):
    """Real request_regen: many requests while running -> regenerate runs at most twice."""
    import importlib
    import threading

    lib = importlib.reload(library)  # undo the fixture's monkeypatch on this module object
    started, release, runs = threading.Event(), threading.Event(), []

    def slow():
        runs.append(1)
        started.set()
        release.wait(2)

    monkeypatch.setattr(lib, "regenerate", slow)
    lib.request_regen()
    started.wait(2)
    for _ in range(5):
        lib.request_regen()
    release.set()
    for _ in range(100):
        if not lib.is_running():
            break
        threading.Event().wait(0.02)
    assert len(runs) == 2 and not lib.is_running()
