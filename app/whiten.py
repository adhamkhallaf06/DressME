"""Give photos already in the closet a white background.

    .venv/bin/python -m app.whiten

Originals are copied to data/originals/ first, so nothing is lost.
"""
import shutil

from . import config, db, images


def main() -> None:
    if not config.REMOVE_BG:
        print("DRESSME_REMOVE_BG is off; nothing to do.")
        return
    backup = config.DATA_DIR / "originals"
    backup.mkdir(exist_ok=True)
    items = db.list_items()
    for n, item in enumerate(items, 1):
        name = item.image_url.rsplit("/", 1)[-1]
        path = config.UPLOAD_DIR / name
        if not path.exists():
            continue
        if (backup / name).exists():
            print(f"[{n}/{len(items)}] {name}: already done, skipping")
            continue
        shutil.copy2(path, backup / name)
        original = path.read_bytes()
        cleaned = images.white_background(original)
        path.write_bytes(cleaned)
        print(f"[{n}/{len(items)}] {name}: {'white background' if cleaned != original else 'kept as-is'}")


if __name__ == "__main__":
    main()
