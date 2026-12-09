# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Indian wedding photographers: solo shooters and small 2 to 3 person studios who cull their own weddings, and larger studios where editors cull for several photographers. A wedding runs over two or three days (haldi, mehendi, sangeet, baraat, pheras, vidaai, reception) and produces 2,000 to 5,000 frames, often from two cameras. The job: cull those frames, get the couple's picks, and deliver an album, usually alone and late at night.

## Product Purpose

ShaadiLens is a free Windows desktop app that runs on the photographer's own PC and opens in the browser. It reads a whole wedding, sorts frames by ceremony, scores each one for print, flags blur and closed eyes, groups bursts and near-duplicates, and exports the album. Success: a photographer goes from memory card to a delivered album faster, without uploading the couple's photos anywhere.

## Positioning

Built around Indian ceremonies (templates for Hindu North and South Indian, Muslim Nikah, Sikh Anand Karaj and Christian church weddings), fully offline, free, and covering cull, client proofing and album delivery in one app. Paid tools (Aftershoot, Imagen) are subscriptions or per photo and are not built for Indian ceremonies; Indian services (Premagic and similar) focus on online galleries, not culling.

## Operating Context

Photographers copy cards to a drive, cull in Lightroom or similar, share proofs with couples over WhatsApp, and send print PDFs to album labs. ShaadiLens reads folders in place, exports .xmp sidecars for Lightroom, a single-file proofing gallery the couple opens on a phone, a 300 dpi PDF for the lab and a ZIP by ceremony.

## Capabilities and Constraints

- Windows 10 and 11, 64-bit installer (about 120 MB) and a portable ZIP. No Mac installer; source runs anywhere with Python 3.11.
- Not code-signed: Windows SmartScreen warns on first run.
- Does not edit or retouch photos.
- Closed-eye check is a heuristic and can flag sunglasses and side profiles.
- Optional Cloud AI captions use the photographer's own key; everything else is offline.
- Website: static HTML/CSS in `docs/`, served by GitHub Pages. Downloads come from GitHub Releases (`releases/latest/download/ShaadiLens-Setup.exe`).

## Brand Commitments

The product name is ShaadiLens. No visual element is binding: logo, colours, type and motifs may all change.

## Evidence on Hand

No testimonials, user counts, press, customer logos or real wedding photos exist. The demo uses 22 synthetic sample frames (`sample_photos/`), which look artificial and must not be shown as real photography. Future work must not invent testimonials, ratings, download counts or customer names.

## Product Principles

1. The couple's photos stay on the photographer's PC.
2. The photographer makes the final call; the app suggests and sorts.
3. Speak the photographer's language: ceremonies, cards, bursts, the lab, the couple's picks.
4. Free and honest: state limits (SmartScreen, heuristic checks, no Mac installer) plainly.

## Accessibility & Inclusion

Many visitors are on phones over mobile data in India: the site must load fast and work well at 360 px wide. Respect reduced-motion preferences.
