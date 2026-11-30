# DressMe

Photograph your clothes and DressMe builds outfits from them, based on today's weather and where you're going.

- **Claude Haiku 5.5** tags each photo (category, colors, warmth, formality…) and picks the outfits
- **Open-Meteo** supplies the weather (free, no key)
- Runs locally with FastAPI and SQLite; photos stay in `data/`

## Setup
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then put your ANTHROPIC_API_KEY in .env
.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Open http://localhost:8000. On your phone, use `http://<your-mac's-ip>:8000` while on the same Wi-Fi.

## Use
1. **Add clothes**: upload photos, one item per photo
2. **Closet**: check the tags and fix anything Claude got wrong
3. **Get dressed**: enter where you're going and your city, then tap *Dress me*

## Saved outfits vs. live
Whenever the closet changes, one background Claude call builds a library of saved outfits:
5 feels-like temperature bands × 5 preset occasions (work, casual, date, gym, formal) × rain or dry,
with 3 outfits each. It runs once after each upload batch, edit or delete.

- **Preset occasion with no notes:** outfits come straight from the database, instantly and with no Claude call.
- **Typed occasion, added notes, or no saved outfits for that situation yet:** a live Claude call.

## Tests
```bash
.venv/bin/python -m pytest
```

## Cost
Haiku 5.5 costs $0.10 per 1M input tokens and $0.50 per 1M output tokens. Tagging a photo and asking for outfits each cost a small fraction of a cent. For smarter styling, set `DRESSME_MODEL=claude-sonnet-5-5` in `.env`.
# DressME
