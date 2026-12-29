import json
import sqlite3
from contextlib import contextmanager

from . import config
from .models import ClothingItem, ItemTags

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    tags TEXT NOT NULL,
    in_laundry INTEGER NOT NULL DEFAULT 0,
    has_original INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS outfits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    temp_band TEXT NOT NULL,
    occasion TEXT NOT NULL,
    rainy INTEGER NOT NULL,
    item_ids TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS outfits_bucket ON outfits (temp_band, occasion, rainy);
CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_ids TEXT NOT NULL,
    occasion TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS wear_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_ids TEXT NOT NULL,
    worn_date TEXT NOT NULL DEFAULT (date('now')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

_initialized_db: tuple[str, int] | None = None


def init() -> None:
    """Create tables and apply lightweight column migrations once per database file."""
    global _initialized_db
    existed = config.DB_PATH.exists()
    conn = sqlite3.connect(config.DB_PATH)
    try:
        conn.executescript(SCHEMA)
        if existed:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
            if "in_laundry" not in cols:
                conn.execute("ALTER TABLE items ADD COLUMN in_laundry INTEGER NOT NULL DEFAULT 0")
            if "has_original" not in cols:
                conn.execute("ALTER TABLE items ADD COLUMN has_original INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    finally:
        conn.close()
    stat = config.DB_PATH.stat()
    _initialized_db = (str(config.DB_PATH), stat.st_ino)


@contextmanager
def connect():
    if not config.DB_PATH.exists() or _initialized_db != (str(config.DB_PATH), config.DB_PATH.stat().st_ino):
        init()
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row_to_item(row: sqlite3.Row) -> ClothingItem:
    return ClothingItem(
        id=row["id"],
        image_url=f"/uploads/{row['filename']}",
        tags=ItemTags.model_validate_json(row["tags"]),
        in_laundry=bool(row["in_laundry"]),
        has_original=bool(row["has_original"]),
    )


def add_item(filename: str, tags: ItemTags, has_original: bool = False) -> ClothingItem:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO items (filename, tags, has_original) VALUES (?, ?, ?)",
            (filename, tags.model_dump_json(), int(has_original)),
        )
        row = conn.execute("SELECT * FROM items WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_item(row)


def list_items() -> list[ClothingItem]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM items ORDER BY id DESC").fetchall()
    return [_row_to_item(r) for r in rows]


def get_item(item_id: int) -> ClothingItem | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def update_tags(item_id: int, tags: ItemTags) -> ClothingItem | None:
    with connect() as conn:
        conn.execute("UPDATE items SET tags = ? WHERE id = ?", (tags.model_dump_json(), item_id))
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def set_laundry(item_id: int, in_laundry: bool) -> ClothingItem | None:
    with connect() as conn:
        conn.execute("UPDATE items SET in_laundry = ? WHERE id = ?", (int(in_laundry), item_id))
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def update_photo(item_id: int, filename: str, has_original: bool) -> tuple[str | None, ClothingItem | None]:
    """Swap an item's stored filename; returns (old_filename, updated_item)."""
    with connect() as conn:
        old = conn.execute("SELECT filename FROM items WHERE id = ?", (item_id,)).fetchone()
        if not old:
            return None, None
        conn.execute(
            "UPDATE items SET filename = ?, has_original = ? WHERE id = ?",
            (filename, int(has_original), item_id),
        )
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return old["filename"], _row_to_item(row)


def get_filename(item_id: int) -> str | None:
    with connect() as conn:
        row = conn.execute("SELECT filename FROM items WHERE id = ?", (item_id,)).fetchone()
    return row["filename"] if row else None


def delete_item(item_id: int) -> str | None:
    """Delete an item and any saved outfit using it; returns the filename to remove."""
    with connect() as conn:
        row = conn.execute("SELECT filename FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.execute(
            "DELETE FROM outfits WHERE EXISTS "
            "(SELECT 1 FROM json_each(outfits.item_ids) WHERE value = ?)",
            (item_id,),
        )
    return row["filename"]


# --- saved outfits ---

def replace_outfits(rows: list[tuple[str, str, bool, list[int]]]) -> None:
    """Swap the whole saved-outfit library in one transaction."""
    with connect() as conn:
        conn.execute("DELETE FROM outfits")
        conn.executemany(
            "INSERT INTO outfits (temp_band, occasion, rainy, item_ids) VALUES (?, ?, ?, ?)",
            [(band, occ, int(rainy), json.dumps(ids)) for band, occ, rainy, ids in rows],
        )


def find_outfits(temp_band: str, occasion: str, rainy: bool) -> list[list[int]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT item_ids FROM outfits WHERE temp_band = ? AND occasion = ? AND rainy = ? ORDER BY id",
            (temp_band, occasion, int(rainy)),
        ).fetchall()
    return [json.loads(r["item_ids"]) for r in rows]


def count_outfits() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM outfits").fetchone()[0]


# --- favorites & wear history ---

def add_favorite(item_ids: list[int], occasion: str = "", note: str = "") -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO favorites (item_ids, occasion, note) VALUES (?, ?, ?)",
            (json.dumps(item_ids), occasion, note),
        )
        return cur.lastrowid


def list_favorites() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT id, item_ids, occasion, note FROM favorites ORDER BY id DESC").fetchall()
    return [
        {"id": r["id"], "item_ids": json.loads(r["item_ids"]), "occasion": r["occasion"], "note": r["note"]}
        for r in rows
    ]


def delete_favorite(fav_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM favorites WHERE id = ?", (fav_id,))
        return cur.rowcount > 0


def log_wear(item_ids: list[int]) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO wear_log (item_ids) VALUES (?)", (json.dumps(item_ids),))


def recent_wears(days: int = 3, limit: int = 10) -> list[list[int]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT item_ids FROM wear_log WHERE worn_date >= date('now', ?) ORDER BY id DESC LIMIT ?",
            (f"-{days} days", limit),
        ).fetchall()
    return [json.loads(r["item_ids"]) for r in rows]
