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
"""


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row_to_item(row: sqlite3.Row) -> ClothingItem:
    return ClothingItem(
        id=row["id"],
        image_url=f"/uploads/{row['filename']}",
        tags=ItemTags.model_validate_json(row["tags"]),
    )


def add_item(filename: str, tags: ItemTags) -> ClothingItem:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO items (filename, tags) VALUES (?, ?)",
            (filename, tags.model_dump_json()),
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
