# ShaadiLens

ShaadiLens is a Windows desktop app for Indian wedding photographers. It reads a whole wedding (2,000 to 5,000 frames), sorts the frames by ceremony, scores each one for print, flags blurry shots and closed eyes, and helps you cull to the album. Then it exports a print PDF, a proofing gallery for the couple, a ZIP by ceremony, or ratings for Lightroom.

Everything runs on your PC. Photos are never uploaded anywhere unless you turn on the optional Cloud AI captions with your own key.

![Platform](https://img.shields.io/badge/platform-Windows%20desktop-24211f)
![Privacy](https://img.shields.io/badge/photos-stay%20on%20your%20PC-e3a33b)
![Version](https://img.shields.io/badge/version-1.2.0-e3a33b)
![License](https://img.shields.io/badge/license-MIT-blue)

## Install

Download `ShaadiLens-Setup.exe` from the releases page and run it. You do not need Python. ShaadiLens opens in your browser at http://127.0.0.1:8471, and your weddings are stored in `%LOCALAPPDATA%\ShaadiLens\data`. Uninstalling keeps them. Press Load the demo wedding on the first screen to try every feature with 22 sample frames. To update, open Settings in any wedding and press Check for updates.

To build the installer yourself, install Python 3.11 and (for the Setup.exe) Inno Setup 6, then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

The script also makes a portable `dist\ShaadiLens-windows.zip`. Without Inno Setup you get only the zip.

## Run from source

```powershell
py -3.11 -m pip install -r requirements.txt
py -3.11 scripts/download_models.py
py -3.11 scripts/seed_demo.py
run.bat
```

`seed_demo.py` adds a demo wedding with 22 analysed frames, ceremonies, a top-10 album and a part-done shot list, so you can click through every screen at once. The `data\` folder is gitignored; delete it to start clean.

## Why it exists

A wedding photographer shoots thousands of frames over three days and then spends weeks culling and laying out the album, usually alone and late at night in Lightroom's folder view. ShaadiLens does the sorting, scoring, burst grouping and de-duplication, and leaves the final calls to you.

## What it does

### Bringing photos in

Read a folder in place (Add photos, then Read a folder in place). ShaadiLens reads the card or folder where it is, subfolders included, and never moves, edits or deletes those files. A 50 GB wedding needs no extra 50 GB of disk. The import runs in the background, so you can close the browser tab and come back to a progress bar.

You can also upload files, which copies them into ShaadiLens. Both ways skip a file that is already in the wedding.

RAW files (CR2, CR3, NEF, NRW, ARW, DNG, RW2, ORF, RAF) are read through the JPEG preview inside them. HEIC from iPhones works through `pillow-heif`.

### Scoring, on your PC

Each frame gets a print score from 0 to 100 from its sharpness, exposure, contrast, resolution and faces. ShaadiLens also tags indoor or outdoor, counts faces and smiles, and flags faces whose eyes look closed. The closed-eye check is a heuristic: sunglasses and side profiles can also be flagged, so treat it as a list to look at, not an automatic reject.

Bursts are frames from one camera shot within 2.5 seconds with similar content. The sharpest frame of each burst is marked to keep. Near-duplicates are found by comparing a 64-bit picture hash of every pair.

Second shooters rarely set their camera clock. In Camera clocks you enter how many minutes a camera is off, and its photos move on the timeline. Later imports from that camera move too, and bursts are regrouped.

### Culling

Rate with `1` to `5`, keep with `F`, reject with `X`. Cull session shows unreviewed photos blurriest first and moves on after each call. Ctrl+Z undoes the last 40 changes.

Ceremony templates cover Hindu North and South Indian, Muslim Nikah, Sikh Anand Karaj and Christian church weddings. Sort by ceremony time groups the day into time blocks and assigns each block to a ceremony; you can rename, reorder and add ceremonies per wedding.

The search box takes plain words and ranks the matches: "candid outdoor couple shots during mehendi", "best sharp bride portrait", "eyes closed", "rated 3+", "unreviewed", "photos of Maa". It knows common spellings and synonyms (mehendi, mehndi, henna; pheras, saptapadi).

### People

The People tab finds every face with YuNet and groups them with SFace, both on your PC. Name the groups (Maa, Papa, the couple) and filter the library or search by name. You can merge two groups that are the same person, and names and merges survive a new scan. The scan runs in the background.

### Albums and delivery

Best picks takes the top frames of each ceremony, leaving out weaker burst frames and duplicates, and adds them to an album in one click. Drag to reorder.

An album exports as:

- a PDF album, at 150 dpi for screen proofs or 300 dpi for a print lab, with 6, 2 or 1 photo per page
- a proofing gallery: one HTML file the couple opens on a phone, taps their favourites in, and sends you back as a list. Import client picks favourites those photos for you. Each image carries your watermark.
- a ZIP with one folder per ceremony, with an optional file name prefix such as `RohitIshani_0001.jpg`

Lightroom ratings (Export menu) gives one `.xmp` sidecar per photo with the stars, rejects (rating -1 and the keyword "Rejected"), favourites (red label) and the ceremony as a keyword. Copy them next to your RAW files and choose Metadata, Read Metadata from Files. Lightroom reads sidecars only for RAW files.

### Backup

Back up this wedding saves every rating, name, album and setting, plus the photos ShaadiLens copied, in one ZIP. Restore backup (top bar) opens it as a new wedding on this PC or another one. Photos read in place are not inside the backup, so the restored wedding expects them at the same path.

### Shot list and stats

Each wedding type comes with a list of must-have shots. Match with photos checks your library against it. The Stats tab shows totals, average score, per-ceremony counts, the indoor and outdoor split, ratings and the top frames.

### Optional Cloud AI

In Settings you can point ShaadiLens at any OpenAI-compatible vision endpoint (OpenAI, OpenRouter, a local vLLM). It then writes a caption for each photo and refines tags. This uses your own key and costs money per photo on paid endpoints. The key is stored only in the local database.

## Keyboard shortcuts

| Key | Action | | Key | Action |
|-----|--------|-|-----|--------|
| `/` | Search | | `F` | Favourite |
| `←` `→` | Previous, next photo | | `X` | Reject |
| `A` | Select this photo | | `1`–`5`, `0` | Rate, clear rating |
| `U` | Upload files | | `E` | Album PDF |
| `Esc` | Close, end cull session | | `Ctrl+Z` | Undo |

## Similar tools

Aftershoot, Imagen, Narrative Select and FilterPixel are paid culling tools, most of them subscriptions or per-photo pricing, and some send photos to the cloud. Indian services such as Premagic and Photon Weddifly focus on online galleries and guest face search. ShaadiLens is free, offline, and built around Indian ceremonies, client proofing and album delivery in one place. It does not edit or retouch photos.

## Tests

```powershell
py -3.11 -m pip install pytest httpx
py -3.11 -m pytest tests -q
```

67 tests cover the image analysis, search, face grouping and merges, RAW import, folder import, camera clocks, closed eyes, background jobs, backup and restore, the demo wedding, the PDF, ZIP, XMP and gallery exports, and the API from upload to export. They run against a temporary data folder.

```
ShaadiLens/
├── app/           db, analysis, faces, search, cloud_ai, export, backup, jobs, raw, main (API)
├── static/        index.html, styles.css, app.js
├── models/        YuNet and SFace ONNX files (gitignored; scripts/download_models.py fetches them)
├── scripts/       launcher.py, build_windows.ps1, installer.iss, download_models.py, seed_demo.py
├── tests/         pytest suite
├── sample_photos/ 22 synthetic frames for the demo
└── data/          created on first run, gitignored
```

Stack: FastAPI, SQLite, Pillow, OpenCV (YuNet and SFace), NumPy, plain JavaScript and CSS. There is no build step for the interface.

## Troubleshooting

- Port 8471 busy: run `py -3.11 -m uvicorn app.main:app --port 8472` and open that address.
- People tab says the models are missing: run `py -3.11 scripts/download_models.py` once.
- A HEIC file fails: export it as JPEG.
- Indoor or outdoor is wrong: it is a simple colour heuristic. Change it in the photo viewer.
- A restored wedding shows "File missing on disk": its photos were read in place from a folder that is not on this PC. Copy that folder to the same path.
- To reset everything, close the app and delete the `data` folder.

## License

MIT, see [LICENSE](LICENSE).

## Contributing

Issues and pull requests are welcome. `py -3.11 -m pytest tests -q` must pass, and a before and after screenshot helps for interface changes. Versions follow semver: features raise the minor number, fixes the patch number.
