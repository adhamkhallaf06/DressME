"""Background regeneration of the saved-outfit library.

Requests coalesce: if a regen is already running, a new request just marks the
library dirty and the running worker does one more pass when it finishes.
"""

import logging
import threading

from . import ai, db

log = logging.getLogger("dressme.library")

_running = threading.Lock()
_pending = threading.Event()
status = {"error": None}


def is_running() -> bool:
    return _running.locked()


def regenerate() -> None:
    items = db.list_items()
    if len(items) < 2:
        db.replace_outfits([])
        return
    rows = ai.generate_library(items)
    # The closet may have changed while Claude was thinking; drop stale items.
    current = {i.id for i in db.list_items()}
    db.replace_outfits([r for r in rows if set(r[3]) <= current])
    log.info("Saved %d outfits", len(rows))


def _worker() -> None:
    while True:
        try:
            while _pending.is_set():
                _pending.clear()
                try:
                    regenerate()
                    status["error"] = None
                except Exception as e:  # keep the worker alive; surface via status
                    log.exception("Outfit library regeneration failed")
                    status["error"] = str(e)
        finally:
            _running.release()
        # Catch a request that arrived between the last check and release().
        if not (_pending.is_set() and _running.acquire(blocking=False)):
            return


def request_regen() -> None:
    _pending.set()
    if _running.acquire(blocking=False):
        threading.Thread(target=_worker, daemon=True).start()
