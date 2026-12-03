import base64
import secrets

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from contextlib import asynccontextmanager

from . import ai, config, db, images, library, weather
from .models import PRESET_OCCASIONS, ClothingItem, ItemTags, OutfitRequest


@asynccontextmanager
async def lifespan(app: FastAPI):
    # First run with an existing closet but no saved outfits: build them.
    if len(db.list_items()) >= 2 and db.count_outfits() == 0:
        library.request_regen()
    yield


app = FastAPI(title="DressMe", lifespan=lifespan)
STATIC = config.ROOT / "static"


@app.middleware("http")
async def require_password(request: Request, call_next):
    """HTTP Basic auth gate, on only when DRESSME_PASSWORD is set (e.g. behind a public tunnel)."""
    if config.PASSWORD:
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                _, _, given = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(given.encode(), config.PASSWORD.encode())
            except (ValueError, UnicodeDecodeError):
                pass
        if not ok:
            return Response(
                "Password required", status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="dressme"'},
            )
    return await call_next(request)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def get_config():
    return {"default_city": config.DEFAULT_CITY, "model": config.MODEL}


@app.get("/api/items", response_model=list[ClothingItem])
def list_items():
    return db.list_items()


@app.post("/api/items")
def upload_items(files: list[UploadFile] = File(...)):
    """Upload one or more photos; each is tagged by Claude. Returns successes + per-file errors."""
    added, errors = [], []
    for f in files:
        try:
            raw = f.file.read(MAX_UPLOAD_BYTES + 1)
            if len(raw) > MAX_UPLOAD_BYTES:
                raise images.BadImage("File is larger than 20 MB")
            jpeg = images.white_background(images.normalize(raw))
            tags = ai.tag_item(jpeg)
            added.append(db.add_item(images.save(jpeg), tags))
        except (images.BadImage, ai.AIError) as e:
            errors.append({"file": f.filename, "error": str(e)})
    if not added and errors:
        raise HTTPException(400, detail=errors)
    return {"added": added, "errors": errors}


@app.patch("/api/items/{item_id}", response_model=ClothingItem)
def edit_item(item_id: int, tags: ItemTags):
    item = db.update_tags(item_id, tags)
    if not item:
        raise HTTPException(404, "Item not found")
    library.request_regen()
    return item


@app.delete("/api/items/{item_id}")
def delete_item(item_id: int):
    filename = db.delete_item(item_id)
    if not filename:
        raise HTTPException(404, "Item not found")
    images.remove(filename)
    library.request_regen()
    return {"ok": True}


@app.post("/api/library/regenerate")
def regenerate_library():
    """Called by the UI after a batch of uploads finishes (one call per batch, not per photo)."""
    library.request_regen()
    return library_status()


@app.get("/api/library/status")
def library_status():
    return {
        "updating": library.is_running(),
        "saved_outfits": db.count_outfits(),
        "error": library.status["error"],
    }


@app.get("/api/weather")
def get_weather(city: str):
    try:
        return weather.get_weather(city)
    except weather.WeatherError as e:
        raise HTTPException(400, str(e))


@app.post("/api/outfits")
def outfits(req: OutfitRequest):
    items = db.list_items()
    if len(items) < 2:
        raise HTTPException(400, "Add at least a couple of clothing items first")

    w, weather_error = None, None
    city = (req.city or config.DEFAULT_CITY).strip()
    if city:
        try:
            w = weather.get_weather(city)
        except weather.WeatherError as e:
            weather_error = str(e)

    by_id = {i.id: i for i in items}

    def respond(outfit_ids: list[list[int]], source: str):
        outfits = [[by_id[i] for i in ids if i in by_id] for ids in outfit_ids]
        return {
            "weather": w,
            "weather_error": weather_error,
            "source": source,
            "outfits": [{"items": o} for o in outfits if o],
        }

    # Preset occasion + known weather + no notes -> serve saved outfits instantly.
    occasion = req.occasion.strip().lower()
    if w and occasion in PRESET_OCCASIONS and not (req.notes or "").strip():
        saved = db.find_outfits(weather.temp_band(w), occasion, weather.is_rainy(w))
        if saved:
            return respond(saved, "saved")

    # Otherwise (custom occasion, notes, no weather, or library not built yet) ask live.
    try:
        suggestions = ai.suggest_outfits(items, w, req.occasion, req.notes)
    except ai.AIError as e:
        raise HTTPException(e.status, str(e))
    return respond([s.item_ids for s in suggestions], "live")


app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
