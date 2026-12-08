"""Exports: printable PDF album, single-file shareable HTML gallery, ZIP by ceremony."""
import base64
import io
import json
import os
import re
import zipfile
import html as html_mod

from PIL import Image, ImageDraw, ImageFont, ImageOps

MAROON = (74, 14, 24)
MAROON_DEEP = (45, 8, 15)
GOLD = (212, 175, 55)
CREAM = (245, 234, 217)


def _font(size, bold=False):
    candidates = [
        "C:/Windows/Fonts/georgiab.ttf" if bold else "C:/Windows/Fonts/georgia.ttf",
        "C:/Windows/Fonts/timesbd.ttf" if bold else "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _gradient(size, top, bottom):
    w, h = size
    base = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        base.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return base.resize((w, h))


def _load_oriented(path):
    img = Image.open(path)
    return ImageOps.exif_transpose(img).convert("RGB")


def _fit(img, max_w, max_h):
    im = img.copy()
    im.thumbnail((max_w, max_h), Image.LANCZOS)
    return im


LAYOUTS = {"grid": (2, 3), "pair": (1, 2), "single": (1, 1)}  # columns, rows per page


def iter_pages(cover: dict, sections: list, watermark: str = "", dpi: int = 150, layout: str = "grid"):
    """Yield album pages one at a time. dpi 150 is a screen proof, 300 is for a print lab.
    All sizes below are drawn for 150 dpi and scaled by k."""
    k = dpi / 150
    S = lambda v: int(round(v * k))  # noqa: E731
    W, H = S(1240), S(1754)  # A4
    cols, rows = LAYOUTS.get(layout, LAYOUTS["grid"])

    # ---- cover page ----
    page = _gradient((W, H), MAROON, MAROON_DEEP)
    draw = ImageDraw.Draw(page)
    draw.rounded_rectangle([S(40), S(40), W - S(40), H - S(40)], radius=S(18), outline=GOLD, width=S(6))
    draw.rounded_rectangle([S(56), S(56), W - S(56), H - S(56)], radius=S(12), outline=GOLD, width=S(2))
    title = (cover.get("couple_names") or "Wedding Album").upper()
    f_title, f_sub, f_small = _font(S(84), bold=True), _font(S(30)), _font(S(24))
    y = H // 2 - S(240)
    lines, cur = [], ""
    for wd in title.split():
        trial = (cur + " " + wd).strip()
        if draw.textbbox((0, 0), trial, font=f_title)[2] > W - S(160) and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    if cur:
        lines.append(cur)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=f_title)
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y), line, font=f_title, fill=CREAM)
        y += S(100)
    draw.line([(W / 2 - S(180), y + S(10)), (W / 2 + S(180), y + S(10))], fill=GOLD, width=S(3))
    date_line = cover.get("wedding_date") or ""
    if date_line:
        bbox = draw.textbbox((0, 0), date_line, font=f_sub)
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y + S(30)), date_line, font=f_sub, fill=GOLD)
        y += S(90)
    venue = cover.get("venue") or ""
    if venue:
        bbox = draw.textbbox((0, 0), venue, font=f_small)
        draw.text(((W - (bbox[2] - bbox[0])) / 2, y + S(34)), venue, font=f_small, fill=(220, 205, 180))
    if cover.get("cover_photo") and os.path.exists(cover["cover_photo"]):
        cover_img = _fit(_load_oriented(cover["cover_photo"]), S(480), S(640))
        px, py = W - cover_img.width - S(130), S(150)
        frame = Image.new("RGB", (cover_img.width + S(44), cover_img.height + S(90)), (255, 255, 255))
        frame.paste(cover_img, (S(22), S(22)))
        page.paste(frame, (px, py))
        draw = ImageDraw.Draw(page)
        draw.rounded_rectangle([px, py, px + frame.width, py + frame.height], radius=S(4), outline=GOLD, width=S(3))
    footer = "WEDDING ALBUM"
    bbox = draw.textbbox((0, 0), footer, font=f_small)
    draw.text(((W - (bbox[2] - bbox[0])) / 2, H - S(150)), footer, font=f_small, fill=GOLD)
    yield page

    # ---- content pages ----
    page_no = 0
    per_page = cols * rows
    gap = S(20)
    cell_w = (W - S(140) - gap * (cols - 1)) // cols
    cell_h = (H - S(160) - S(80) - gap * (rows - 1)) // rows
    for section in sections:
        photos = section["photos"]
        for start in range(0, len(photos), per_page):
            page_no += 1
            page = Image.new("RGB", (W, H), (250, 247, 240))
            draw = ImageDraw.Draw(page)
            draw.rectangle([0, 0, W, S(130)], fill=MAROON)
            draw.rectangle([0, S(130), W, S(138)], fill=GOLD)
            draw.text((S(70), S(34)), section["name"].upper(), font=_font(S(46), bold=True), fill=CREAM)
            draw.text((W - S(130), S(52)), str(page_no), font=_font(S(34)), fill=GOLD)
            for i, path in enumerate(photos[start:start + per_page]):
                col, row = i % cols, i // cols
                x0 = S(70) + col * (cell_w + gap)
                y0 = S(160) + row * (cell_h + gap)
                try:
                    img = _fit(_load_oriented(path), cell_w - S(60), cell_h - S(70))
                except Exception:
                    continue
                frame_w, frame_h = img.width + S(28), img.height + S(46)
                frame = Image.new("RGB", (frame_w, frame_h), (255, 255, 255))
                frame.paste(img, (S(14), S(12)))
                fx, fy = x0 + (cell_w - frame_w) // 2, y0 + (cell_h - frame_h) // 2
                page.paste(frame, (fx, fy))
                ImageDraw.Draw(page).rectangle([fx, fy, fx + frame_w, fy + frame_h],
                                               outline=(225, 218, 205), width=S(2))
            text = watermark or cover.get("photographer") or ""
            if text:
                f = _font(S(26), bold=True)
                tw = draw.textbbox((0, 0), text, font=f)[2]
                draw.text((W - tw - S(40), H - S(46)), text, font=f, fill=(110, 40, 45))
            yield page

    # back cover: one for the whole album, not one per ceremony
    back = _gradient((W, H), MAROON_DEEP, MAROON)
    draw = ImageDraw.Draw(back)
    draw.rounded_rectangle([S(40), S(40), W - S(40), H - S(40)], radius=S(18), outline=GOLD, width=S(4))
    msg = "Made with ShaadiLens"
    f = _font(S(30))
    bbox = draw.textbbox((0, 0), msg, font=f)
    draw.text(((W - (bbox[2] - bbox[0])) / 2, H / 2), msg, font=f, fill=GOLD)
    yield back


def build_pages(cover: dict, sections: list, watermark: str = "", dpi: int = 150, layout: str = "grid"):
    """Return list of PIL pages (used by tests and previews)."""
    return list(iter_pages(cover, sections, watermark, dpi, layout))


def build_pdf(cover: dict, sections: list, watermark: str = "", dpi: int = 150, layout: str = "grid") -> bytes:
    """sections: list of {name, photos:[path]}. Returns PDF bytes.
    Each page is kept as a compressed JPEG until the PDF is written: a 300 dpi A4 page is
    26 MB raw, so 100 raw pages would not fit in memory."""
    pages = []
    for p in iter_pages(cover, sections, watermark, dpi, layout):
        buf = io.BytesIO()
        p.save(buf, "JPEG", quality=92, dpi=(dpi, dpi))
        pages.append(Image.open(io.BytesIO(buf.getvalue())))
    out = io.BytesIO()
    pages[0].save(out, format="PDF", save_all=True, append_images=pages[1:], resolution=float(dpi))
    return out.getvalue()


def build_share_html(cover: dict, sections: list, watermark: str = "", max_px: int = 1000) -> str:
    """Self-contained single HTML file with base64-embedded images + lightbox + client proofing.

    sections: [{name, photos:[{"path":…, "name":…, "id":…}, …]}]
    """
    esc = html_mod.escape
    couple = cover.get('couple_names') or 'Our Wedding'
    proof_key = re.sub(r"[^A-Za-z0-9]+", "-", f"{couple}-{cover.get('wedding_date') or ''}").strip("-").lower()
    watermark_text = watermark or cover.get("photographer") or ""
    couple_js = json.dumps(couple).replace('</', '<\\/')
    date_js = json.dumps(cover.get('wedding_date') or '').replace('</', '<\\/')
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>{esc(couple)} — Wedding Album</title>",
        "<style>",
        "body{margin:0;background:#171010;color:#f5ead9;font-family:Georgia,'Times New Roman',serif;}",
        "header{text-align:center;padding:56px 20px 30px;background:linear-gradient(160deg,#3a0a14,#1d090d);border-bottom:2px solid #d4af37;}",
        "h1{font-size:clamp(28px,5vw,52px);letter-spacing:2px;margin:0 0 10px;color:#f5ead9;text-transform:uppercase;}",
        ".gold{color:#d4af37;font-size:15px;letter-spacing:4px;text-transform:uppercase;}",
        ".proof-hint{color:#b9a98f;font-size:13px;margin-top:18px;font-style:italic;}",
        "h2{color:#d4af37;font-size:15px;letter-spacing:6px;text-transform:uppercase;margin:46px auto 14px;max-width:1100px;padding:0 16px;border-bottom:1px solid rgba(212,175,55,.35);padding-bottom:10px;}",
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px;max-width:1100px;margin:0 auto;padding:0 16px;}",
        ".card{position:relative;background:#241a17;border:2px solid rgba(212,175,55,.14);border-radius:10px;overflow:hidden;cursor:pointer;transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease;}",
        ".card:hover{transform:translateY(-4px);box-shadow:0 14px 34px rgba(0,0,0,.5);}",
        ".card img{width:100%;height:260px;object-fit:cover;display:block;}",
        ".card .tick{position:absolute;top:12px;right:12px;width:34px;height:34px;border-radius:50%;border:2px solid rgba(255,255,255,.85);background:rgba(10,6,6,.45);display:flex;align-items:center;justify-content:center;transition:all .16s ease;}",
        ".card .tick svg{width:18px;height:18px;opacity:0;transition:opacity .16s;}",
        ".card.picked{border-color:#d4af37;box-shadow:0 0 0 2px #d4af37,0 14px 34px rgba(0,0,0,.55);}",
        ".card.picked .tick{background:#d4af37;border-color:#d4af37;}",
        ".card.picked .tick svg{opacity:1;}",
        ".card .view{position:absolute;top:12px;left:12px;width:34px;height:34px;border-radius:50%;border:2px solid rgba(255,255,255,.5);background:rgba(10,6,6,.45);display:flex;align-items:center;justify-content:center;cursor:zoom-in;}",
        ".card .view svg{width:18px;height:18px;fill:#f5ead9;}",
        ".card .cap{position:absolute;left:0;right:0;bottom:0;padding:16px 10px 8px;background:linear-gradient(transparent,rgba(8,5,5,.78));font-size:11px;color:#cfc2af;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
        "footer{text-align:center;color:#8d7a66;font-size:12px;padding:46px 16px 120px;border-top:1px solid rgba(212,175,55,.15);margin-top:56px;letter-spacing:1px;}",
        "#proofBar{position:fixed;bottom:0;left:0;right:0;z-index:60;background:rgba(23,16,16,.92);backdrop-filter:blur(10px);border-top:1px solid rgba(212,175,55,.35);display:flex;align-items:center;justify-content:center;gap:14px;padding:12px 16px;flex-wrap:wrap;}",
        "#selCount{color:#d4af37;font-size:15px;min-width:110px;text-align:center;}",
        ".pbtn{background:transparent;border:1px solid rgba(212,175,55,.4);color:#f5ead9;border-radius:999px;padding:9px 18px;font-size:13px;font-family:inherit;cursor:pointer;transition:all .15s;}",
        ".pbtn:hover{border-color:#d4af37;color:#e8c65a;}",
        ".pbtn-gold{background:linear-gradient(180deg,#e8c65a,#d4af37);color:#3a2503;border:none;font-weight:700;}",
        ".pbtn-gold:hover{color:#3a2503;filter:brightness(1.06);}",
        "#toast{position:fixed;bottom:78px;left:50%;transform:translateX(-50%);background:#2e211d;border:1px solid #d4af37;border-radius:10px;padding:10px 20px;font-size:13px;display:none;z-index:70;}",
        "#lb{position:fixed;inset:0;background:rgba(8,4,4,.92);display:none;align-items:center;justify-content:center;z-index:99;}",
        "#lb img{max-width:94vw;max-height:92vh;border:4px solid #d4af37;border-radius:6px;}",
        "@media(max-width:640px){#proofBar{gap:8px;padding:10px 8px}.pbtn{padding:8px 12px;font-size:12px}}",
        "</style></head><body>",
        f"<header><div class='gold'>The Wedding Album</div><h1>{esc(couple)}</h1>",
        f"<div class='gold'>{esc(cover.get('wedding_date') or '')}{(' · ' + esc(cover['venue'])) if cover.get('venue') else ''}</div>",
        "<div class='proof-hint'>Tap any photo to mark it as one you love — your photographer receives your favourites.</div></header>",
    ]
    for section in sections:
        if not section["photos"]:
            continue
        parts.append(f"<h2>{esc(section['name'])}</h2><div class='grid'>")
        for photo in section["photos"]:
            path, fname, pid = photo["path"], photo["name"], photo["id"]
            try:
                img = _load_oriented(path)
                img.thumbnail((max_px, max_px), Image.LANCZOS)
                if watermark_text:
                    img = _stamp_watermark(img, watermark_text)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=78)
                b64 = base64.b64encode(buf.getvalue()).decode()
            except Exception:
                continue
            parts.append(
                f"<div class='card' data-name=\"{esc(fname)}\" data-id=\"{pid}\">"
                f"<img loading='lazy' src='data:image/jpeg;base64,{b64}' alt='{esc(section['name'])} — {esc(fname)}'>"
                f"<div class='view' role='button' aria-label='View larger'><svg viewBox='0 0 24 24'><path d='M12 4.5C7 4.5 2.7 7.6 1 12c1.7 4.4 6 7.5 11 7.5s9.3-3.1 11-7.5C21.3 7.6 17 4.5 12 4.5zm0 12.2a4.7 4.7 0 1 1 0-9.4 4.7 4.7 0 0 1 0 9.4z'/></svg></div>"
                f"<div class='tick'><svg viewBox='0 0 24 24'><path d='M9.5 16.2 5.8 12.5l-1.8 1.8 5.5 5.5 12-12-1.8-1.8z' fill='#2d1c05'/></svg></div>"
                f"<div class='cap'>{esc(fname)}</div></div>"
            )
        parts.append("</div>")
    parts.append(
        "<footer>" + esc(watermark_text or "Captured with love") + "</footer>"
        "<div id='proofBar'>"
        "<span id='selCount'>0 favourites</span>"
        "<button class='pbtn' id='selAll'>Select all</button>"
        "<button class='pbtn' id='selClear'>Clear</button>"
        "<button class='pbtn' id='selCopy'>Copy list</button>"
        "<button class='pbtn pbtn-gold' id='selDownload'>Download my picks</button>"
        "</div>"
        "<div id='toast'></div>"
        "<div id='lb' onclick=\"this.style.display='none'\"><img id='lbimg' alt='Preview'></div>"
        "<script>\n"
        f"var PROOF_KEY = '{proof_key}'; var COUPLE = {couple_js}; var DATE = {date_js};\n"
        "var selected = new Set(JSON.parse(localStorage.getItem(PROOF_KEY) || '[]'));\n"
        "var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));\n"
        "function keyOf(c){ return c.getAttribute('data-name') + ' #' + c.getAttribute('data-id'); }\n"
        "var countEl = document.getElementById('selCount'); var lb = document.getElementById('lb'); var lbimg = document.getElementById('lbimg');\n"
        "var toast = document.getElementById('toast');\n"
        "function showToast(msg){ toast.textContent = msg; toast.style.display='block'; setTimeout(function(){toast.style.display='none'}, 2600); }\n"
        "function persist(){ localStorage.setItem(PROOF_KEY, JSON.stringify(Array.from(selected))); countEl.textContent = selected.size + ' favourite' + (selected.size===1?'':'s'); }\n"
        "function refresh(){ cards.forEach(function(c){ c.classList.toggle('picked', selected.has(keyOf(c))); }); persist(); }\n"
        "cards.forEach(function(card){\n"
        "  card.addEventListener('click', function(ev){\n"
        "    if (ev.target.closest('.view')) { lbimg.src = card.querySelector('img').src; lb.style.display = 'flex'; return; }\n"
        "    var k = keyOf(card);\n"
        "    if (selected.has(k)) { selected.delete(k); refresh(); return; }\n"
        "    selected.add(k); refresh();\n"
        "  });\n"
        "});\n"
        "document.getElementById('selAll').onclick = function(){ cards.forEach(function(c){ selected.add(keyOf(c)); }); refresh(); };\n"
        "document.getElementById('selClear').onclick = function(){ selected.clear(); refresh(); };\n"
        "function buildList(){\n"
        "  var items = Array.from(selected).sort();\n"
        "  var lines = [COUPLE + ' — favourite photos', DATE, ''];\n"
        "  items.forEach(function(n, i){ lines.push((i+1) + '. ' + n); });\n"
        "  lines.push('', '(' + items.length + ' photos)');\n"
        "  return lines.join('\\n');\n"
        "}\n"
        "document.getElementById('selDownload').onclick = function(){\n"
        "  if (!selected.size) { showToast('Tap photos to mark favourites first'); return; }\n"
        "  var blob = new Blob([buildList()], {type: 'text/plain'});\n"
        "  var a = document.createElement('a');\n"
        "  a.href = URL.createObjectURL(blob);\n"
        "  a.download = COUPLE + ' - album picks.txt';\n"
        "  document.body.appendChild(a); a.click(); document.body.removeChild(a);\n"
        "  showToast('Saved ' + selected.size + ' picks — send the file to your photographer');\n"
        "};\n"
        "document.getElementById('selCopy').onclick = function(){\n"
        "  if (!selected.size) { showToast('Tap photos to mark favourites first'); return; }\n"
        "  var txt = buildList();\n"
        "  if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(txt).then(function(){ showToast('Pick list copied — paste it in WhatsApp/email'); }); }\n"
        "  else { var ta = document.createElement('textarea'); ta.value = txt; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); showToast('Pick list copied'); } catch(e) { showToast('Copy failed'); } document.body.removeChild(ta); }\n"
        "};\n"
        "refresh();\n"
        "</script>"
        "</body></html>"
    )
    return "".join(parts)


def _stamp_watermark(img: Image.Image, text: str) -> Image.Image:
    """Burn a subtle studio watermark onto a proof image (bottom-right, legible on any photo)."""
    try:
        rgba = img.convert("RGBA")
        overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        font = _font(max(16, rgba.width // 42), bold=True)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x, y = rgba.width - tw - 24, rgba.height - th - 18
        draw.text((x, y), text, font=font, fill=(245, 234, 217, 200),
                  stroke_width=2, stroke_fill=(30, 16, 14, 220))
        return Image.alpha_composite(rgba, overlay).convert("RGB")
    except Exception:
        return img


def sanitize_folder(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]', "_", str(name or "")).strip().rstrip(".")
    return cleaned or "Ceremony"


def build_zip(sections: list, dest_path: str, prefix: str = "") -> dict:
    """Write the ZIP to dest_path (ZIP_STORED — JPEGs don't compress).

    Returns {"written": int, "missing": [arcname, ...]}. Missing photos are listed
    in a MISSING.txt inside the ZIP instead of being silently dropped.
    """
    safe_prefix = re.sub(r"[^A-Za-z0-9_-]+", "_", prefix).strip("_") if prefix else ""
    written, missing = 0, []
    counter = 0
    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        used = {}
        for section in sections:
            folder = sanitize_folder(section["name"])
            for arcname, path in section["photos"]:
                if safe_prefix:
                    counter += 1
                    ext = os.path.splitext(arcname)[1].lower() or ".jpg"
                    base = f"{folder}/{safe_prefix}_{counter:04d}{ext}"
                else:
                    base = f"{folder}/{arcname}"
                n = used.get(base, 0)
                used[base] = n + 1
                if n:
                    root, ext = os.path.splitext(base)
                    base = f"{root}_{n}{ext}"
                try:
                    zf.write(path, base)
                    written += 1
                except Exception:
                    missing.append(base)
        if missing:
            zf.writestr("MISSING.txt", "These files could not be read and are not in this ZIP:\n\n"
                        + "\n".join(f"  - {m}" for m in missing) + "\n")
    return {"written": written, "missing": missing}


XMP_README = """Lightroom sidecars from ShaadiLens
==================================

Copy each .xmp file next to the original photo with the same name, then in
Lightroom Classic select the photos and choose Metadata > Read Metadata from Files.

- Star rating   -> xmp:Rating (0-5)
- Rejected      -> xmp:Rating -1 and the keyword "Rejected" (filter on the keyword)
- Favourite     -> Red colour label and the keyword "Favourite"
- Ceremony      -> keyword

Lightroom reads .xmp sidecars only for RAW files. JPEG, PNG and similar files keep
their metadata inside the file, so these sidecars do nothing for them.

Two cameras can give the same file name. Those extra sidecars are in
duplicates/<ShaadiLens photo id>/ so that no file overwrites another.
"""


def build_xmp(rating: int, rejected: bool, favorite: bool, keywords: list) -> str:
    """One XMP sidecar packet that Lightroom/Bridge read on 'Read Metadata from Files'."""
    from xml.sax.saxutils import escape
    kws = list(keywords) + (["Rejected"] if rejected else []) + (["Favourite"] if favorite else [])
    label = ' xmp:Label="Red"' if favorite else ""
    subject = ""
    if kws:
        items = "".join(f"<rdf:li>{escape(str(k))}</rdf:li>" for k in kws)
        subject = f"\n   <dc:subject><rdf:Bag>{items}</rdf:Bag></dc:subject>"
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="ShaadiLens">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/"\n'
        f'    xmp:Rating="{-1 if rejected else int(rating or 0)}"{label}>{subject}\n'
        '  </rdf:Description>\n'
        ' </rdf:RDF>\n'
        '</x:xmpmeta>\n'
    )


def build_xmp_zip(photos: list, dest_path: str) -> int:
    """photos: dicts with id, filename, rating, rejected, favorite, ceremony (name or None)."""
    used = set()
    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt", XMP_README)
        for p in photos:
            name = os.path.splitext(os.path.basename(p["filename"]))[0] + ".xmp"
            arc = name if name.lower() not in used else f"duplicates/{p['id']}/{name}"
            used.add(name.lower())
            zf.writestr(arc, build_xmp(p["rating"], bool(p["rejected"]), bool(p["favorite"]),
                                       [p["ceremony"]] if p.get("ceremony") else []))
    return len(photos)
