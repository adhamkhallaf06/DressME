import base64
import io
import secrets
import threading
import zipfile

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from contextlib import asynccontextmanager

from . import ai, config, db, images, library, weather
from .models import (
    PRESET_OCCASIONS,
    ClothingItem,
    FavoriteOutfit,
    FavoriteRequest,
    ItemTags,
    LaundryUpdate,
    OutfitRequest,
    WearRequest,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    if config.REMOVE_BG:
        threading.Thread(target=images.warmup, daemon=True).start()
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
            normalized = images.normalize(raw)
            jpeg = images.white_background(normalized)
            tags = ai.tag_item(jpeg)
            filename, has_orig = images.save_with_original(normalized, jpeg)
            added.append(db.add_item(filename, tags, has_original=has_orig))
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


@app.patch("/api/items/{item_id}/laundry", response_model=ClothingItem)
def set_item_laundry(item_id: int, body: LaundryUpdate):
    item = db.set_laundry(item_id, body.in_laundry)
    if not item:
        raise HTTPException(404, "Item not found")
    return item


@app.post("/api/items/{item_id}/revert-bg", response_model=ClothingItem)
def revert_item_background(item_id: int):
    old_filename = db.get_filename(item_id)
    if not old_filename:
        raise HTTPException(404, "Item not found")
    new_filename = images.revert_to_original(old_filename)
    if not new_filename:
        raise HTTPException(404, "No original photo saved for this item")
    _, item = db.update_photo(item_id, new_filename, has_original=False)
    return item


@app.post("/api/items/{item_id}/photo", response_model=ClothingItem)
def replace_item_photo(item_id: int, file: UploadFile = File(...)):
    if not db.get_item(item_id):
        raise HTTPException(404, "Item not found")
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File is larger than 20 MB")
    try:
        normalized = images.normalize(raw)
    except images.BadImage as e:
        raise HTTPException(400, str(e))
    jpeg = images.white_background(normalized)
    filename, has_orig = images.save_with_original(normalized, jpeg)
    old_filename, item = db.update_photo(item_id, filename, has_original=has_orig)
    if old_filename:
        images.remove(old_filename)
    return item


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
    available = [i for i in items if not i.in_laundry]
    if len(available) < 2:
        raise HTTPException(400, "Add at least a couple of available clothing items first")

    w, weather_error = None, None
    city = (req.city or config.DEFAULT_CITY).strip()
    if city:
        try:
            w = weather.get_weather(city)
        except weather.WeatherError as e:
            weather_error = str(e)

    by_id = {i.id: i for i in items}
    laundry_ids = {i.id for i in items if i.in_laundry}
    recent_wears = db.recent_wears()
    recent_sets = {tuple(sorted(ids)) for ids in recent_wears}

    def respond(entries: list[tuple[list[int], str]], source: str):
        built = []
        for ids, note in entries:
            o = [by_id[i] for i in ids if i in by_id]
            if o:
                built.append({"items": o, "note": note})
        return {
            "weather": w,
            "weather_error": weather_error,
            "source": source,
            "outfits": built,
        }

    # Preset occasion + known weather + no notes + not refreshing -> serve saved outfits instantly.
    occasion = req.occasion.strip().lower()
    if w and occasion in PRESET_OCCASIONS and not (req.notes or "").strip() and not req.refresh:
        saved = [
            ids
            for ids in db.find_outfits(weather.temp_band(w), occasion, weather.is_rainy(w))
            if not (set(ids) & laundry_ids) and tuple(sorted(ids)) not in recent_sets
        ]
        if saved:
            return respond([(ids, "") for ids in saved], "saved")

    # Otherwise (custom occasion, notes, refresh, no weather, or library not built yet) ask live.
    try:
        suggestions = ai.suggest_outfits(
            available, w, req.occasion, req.notes, recent_wears=recent_wears or None
        )
    except ai.AIError as e:
        raise HTTPException(e.status, str(e))
    return respond([(s.item_ids, s.note) for s in suggestions], "live")


@app.get("/api/favorites", response_model=list[FavoriteOutfit])
def list_favorites():
    by_id = {i.id: i for i in db.list_items()}
    out = []
    for f in db.list_favorites():
        items = [by_id[i] for i in f["item_ids"] if i in by_id]
        if items:
            out.append(FavoriteOutfit(id=f["id"], items=items, occasion=f["occasion"], note=f["note"]))
    return out


@app.post("/api/favorites")
def add_favorite(req: FavoriteRequest):
    valid = {i.id for i in db.list_items()}
    ids = [i for i in req.item_ids if i in valid]
    if not ids:
        raise HTTPException(400, "No valid closet items in favorite")
    return {"id": db.add_favorite(ids, req.occasion, req.note)}


@app.delete("/api/favorites/{fav_id}")
def delete_favorite(fav_id: int):
    if not db.delete_favorite(fav_id):
        raise HTTPException(404, "Favorite not found")
    return {"ok": True}


@app.post("/api/wear")
def wear_outfit(req: WearRequest):
    valid = {i.id for i in db.list_items()}
    ids = [i for i in req.item_ids if i in valid]
    if not ids:
        raise HTTPException(400, "No valid closet items")
    db.log_wear(ids)
    return {"ok": True}


@app.get("/api/export")
def export_backup():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if config.DB_PATH.exists():
            zf.write(config.DB_PATH, "dressme.db")
        for folder in (config.UPLOAD_DIR, config.DATA_DIR / "originals"):
            if folder.exists():
                for p in folder.iterdir():
                    if p.is_file():
                        zf.write(p, f"{folder.name}/{p.name}")
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="dressme-backup.zip"'},
    )


app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
