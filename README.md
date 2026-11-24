# ShaadiLens — AI Wedding Album Studio

Local, private, AI-assisted desk for **Indian wedding photographers**: upload every frame,
let ShaadiLens sort them by ceremony, score their print-worthiness, hunt down the keepers,
and export the final album — PDF, shareable page, or ceremony-wise ZIP.

![Platform](https://img.shields.io/badge/platform-Windows%20local%20web%20app-4a0e18)
![Privacy](https://img.shields.io/badge/photos-stay%20on%20your%20machine-d4af37)
![Version](https://img.shields.io/badge/version-1.0.0-d4af37)
![License](https://img.shields.io/badge/license-MIT-blue)

## Demo in 60 seconds

```bat
py -3.11 -m pip install -r requirements.txt
py -3.11 scripts/seed_demo.py
run.bat
```

`seed_demo.py` creates **“Sharma & Kapoor — Demo Wedding”** with 22 pre-analysed frames,
ceremonies auto-assigned, a top-10 album and 5 AI-matched shot-list items — so every feature
is clickable immediately. Delete it in the app anytime; the real `data/` folder is gitignored.

## Why this exists

A wedding photographer shoots 2,000–5,000 frames over three days, then spends **weeks** culling
and laying out the album — usually alone, at 1 a.m., with Lightroom's folder view. ShaadiLens
does the boring 80%: sorting, scoring, bursting, de-duping, naming, and picking the frames that
actually make the album — then exports it client-ready.

## Quick start

```bat
py -3.11 -m pip install -r requirements.txt
run.bat
```

Then open **http://127.0.0.1:8471** (run.bat opens it automatically).

## What it does

### Ingest & auto-analysis (fully offline, on upload)
- **Scene detection** — indoor vs outdoor via sky/foliage ratios
- **Sharpness** — variance of Laplacian; **exposure** — mean brightness; **contrast**
- **Faces & smiles** — OpenCV Haar cascades tag face counts at upload; the **People** tab uses YuNet + SFace for real identity clustering
- **RAW support** — CR2/CR3/NEF/NRW/ARW/DNG/RW2/ORF/RAF import via their embedded JPEG preview (no new dependencies); the RAW master is kept for archival while the app analyses and serves a high-quality JPEG
- **Print-worthiness score** (0–100) — blend of sharpness, exposure, contrast, resolution, faces
- **Bursts** — photos shot ≤2.5s apart, same camera, similar content, become one group; the sharpest frame is auto-marked `BURST PICK`
- **Near-duplicates** — exhaustive vectorised 64-bit dHash scan (catches pairs differing in any bits)
- **EXIF timeline** — one click groups the day into time clusters and assigns them to ceremonies

### People — who's who (fully local face AI)
**People** tab: YuNet (detection) + SFace (128-d embeddings) group every face in the wedding —
the couple, both families, the kids. Rename clusters to Maa / Papa / the Sharma family, then
filter the entire library (or search "photos of Maa") in one click. Wrong clusters can be
**merged** (survives future re-scans) or forgotten. Threshold cosine 0.363; scan runs in
25-photo chunks with a progress bar. Nothing leaves the machine — models ship in this build
(or `py scripts/download_models.py` after a fresh clone).

### Sorting & culling
- Per-photo **star rating, favourite, reject** — fast keyboard culling (`F`, `X`, `1`–`5`)
- **Ceremony tagging** (Mehendi → Pheras → Vidaai → Reception…) with wedding-type templates:
  Hindu North/South Indian, Muslim Nikah, Sikh Anand Karaj, Christian church wedding
- Filters: ceremony · indoor/outdoor · favourites · rejected · unreviewed · best
- Grid multi-select with shift-click range selection, bulk assign/favourite/reject/rate

### Natural-language search
Type what you want, get the best matches ranked:

> "candid outdoor couple shots during mehendi" · "best sharp bride portrait" · "blurry" · "5 star" · "rated 3+" · "unreviewed" · "vidaai"

Offline synonym-aware parser (mehendi/mehndi/henna, pheras/phere/saptapadi, outdoor→garden/lawn/rooftop…).
Ranks by constraint + caption/tag match + quality tiebreak.

### Client proofing (the WhatsApp loop, closed)
The **Proofing gallery** is not just a viewer — the couple taps photos to mark
**favourites** (persisted in their browser), then **Download my picks** / **Copy list** produces a filename list. Back in the app,
**Import client picks** reads that list and favourites the matching photos automatically.
Selection-file names match camera filenames, so leave the ZIP prefix blank until delivery.

### Pro workflows
- **Cull session** — one click: unreviewed photos, blurriest first; F/X rate & reject and auto-advance. The way to burn through 3,000 frames before chai gets cold.
- **Burst review** — every burst group, sharpest frame auto-marked KEEP; reject the rest one click per group or all at once
- **Ceremonies manager** — rename, reorder or add ceremony buckets per wedding (Gauna, Kokam, reception…), straight from the hero bar
- **Undo** — Ctrl+Z restores reject/rate/favourite/ceremony/bulk edits (stack of the last 40 actions)
- **Delete files** — single (lightbox) or bulk (selection) removal from the library
- **Histogram** — live RGB histogram in the lightbox for exposure sanity checks
- **EXIF camera line** — body · focal length · aperture · ISO · shutter, shown per photo
- **Send to Lightroom** — one ZIP of `.xmp` sidecars (stars, reject, favourite as Red label, ceremony keyword). Copy them next to your RAW files, then *Metadata → Read Metadata from Files*. Lightroom reads sidecars only for RAW files, not JPEGs.
- **Delivery prefix** — ZIP export can rename to `RohitIshani_0001.jpg` (off by default to keep proofing names valid)

### Best picks & albums
- **AI best picks** — top-N per ceremony by quality, with burst non-winners and near-duplicates excluded; one click adds the whole set to an album
- **Albums** — drag-to-reorder; exports:
  - **PDF album** — maroon & gold cover, per-ceremony sections, polaroid-style grid
  - **Proofing gallery** — single self-contained HTML (lightbox + favourite picking) — send over WhatsApp/email
  - **ZIP** — photos organized into ceremony folders
- Watermark is burned into every proofing-gallery image and into the PDF album

### Wedding shot list
Auto-generated coverage checklist per wedding type (20/12/11/9/9 must-have shots).
**Auto-match with AI** scans captions + tags + ceremony assignments and checks off what you already got.

### Stats dashboard
Totals, average quality, favourites/rejected, blurry & exposure-issue counts,
per-ceremony bars, indoor/outdoor split, rating distribution, top 6 frames.

### Optional cloud vision (BYO key)
Settings → Cloud AI: any OpenAI-compatible `chat/completions` vision endpoint
(OpenAI, OpenRouter, local vLLM…). When configured, ShaadiLens captions each photo,
refines scene/tags, and flags portfolio-worthy frames. Without a key, everything above
works **fully offline**. Your key is stored only in `data/shaadilens.db` on this machine.

## Keyboard shortcuts

| Key | Action | | Key | Action |
|-----|--------|-|-----|--------|
| `/` | Focus search | | `F` | Favourite |
| `←` `→` | Navigate photos | | `X` | Reject |
| `A` | Select current photo | | `1`–`5` / `0` | Rate / clear |
| `U` | Upload | | `E` | Export album PDF |
| `Esc` | Close panel / end cull | | `Ctrl+Z` | Undo |

## Data & privacy

All photos, thumbnails and the SQLite DB live in `.\data\`. Nothing leaves the machine
(except requests to the Cloud-AI endpoint you explicitly configure). Delete `data\` to reset.

## Stack

FastAPI · SQLite · Pillow · OpenCV DNN (YuNet + SFace) · NumPy · vanilla JS/CSS — no build step.

## Tests

```bat
py -3.11 -m pip install pytest httpx
py -3.11 -m pytest tests -q
```

57 tests cover the CV pipeline, the search ranker, face clustering (+ merges), RAW import,
the export builders (PDF/ZIP/proofing gallery) and the full API (upload → cull → album →
export), all in an isolated temp data dir. `conftest.py` wipes it on session end.

```
ShaadiLens/
├── app/           # db, analysis (CV), faces (YuNet+SFace), search (NLP), cloud_ai, export, main (API)
├── static/        # index.html · styles.css · app.js
├── models/        # YuNet + SFace ONNX (gitignored; fetched by scripts/download_models.py)
├── scripts/       # download_models.py · seed_demo.py
├── tests/         # pytest suite (57 tests)
├── sample_photos/ # 22 synthetic frames for the demo
├── data/          # runtime — gitignored (created on first run)
├── LICENSE · README.md · run.bat · requirements.txt
```

## Troubleshooting

- **Port busy?** `py -3.11 -m uvicorn app.main:app --port 8472` and open that URL.
- **HEIC (iPhone)?** Supported via `pillow-heif`. If a file still fails, re-export as JPEG.
- **Face tab says models are missing?** Run `py scripts/download_models.py` once.
- **Faces not detected in heavy stylized edits?** Expected — YuNet is conservative;
  sharpness/exposure/scene scores are unaffected.
- **Wrong indoor/outdoor calls?** It's a transparent heuristic; override per photo (badge / lightbox) any time.
- **Reset everything:** stop the app, delete `data\`.

## License

MIT — see [LICENSE](LICENSE). Do what you like with it; keep the notice.

## Releasing / contributing

Issues and PRs welcome. Before opening one: `py -3.11 -m pytest tests -q` must pass,
and please attach a before/after screenshot for UI changes.

Versioning is semver-ish from `v1.0.0`: new features in minor, fixes in patch.
The app is intentionally offline-first — network calls happen only when you
configure a Cloud-AI endpoint in Settings.
