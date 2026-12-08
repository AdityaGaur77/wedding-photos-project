"""Natural-language photo search, fully offline.

Parses queries like:
  "candid outdoor shots during the mehendi with the couple"
  "best sharp portrait of the bride"
  "blurry photos"
  "5 star favorites"
into scene/subject/quality/rating constraints and ranks matching photos.
"""
import re

# canonical -> aliases
SYNONYMS = {
    "outdoor": ["outdoor", "outdoors", "outside", "open air", "garden", "lawn", "terrace", "rooftop", "sunlight", "sunny"],
    "indoor": ["indoor", "indoors", "inside", "hall", "banquet", "ballroom", "stage", "mandap", "under the marquee"],
    "mehendi": ["mehendi", "mehndi", "henna"],
    "haldi": ["haldi", "turmeric", "manjal", "mayun"],
    "sangeet": ["sangeet", "sangeeth", "dance night", "music night"],
    "baraat": ["baraat", "barat", "procession", "groom entry", "ghodi"],
    "jaimala": ["jaimala", "varmala", "garland", "maalai"],
    "pheras": ["pheras", "phere", "phera", "saptapadi", "saat phere", "sacred fire", "agni"],
    "vidaai": ["vidaai", "bidai", "rukhsati", "farewell", "departure"],
    "reception": ["reception", "walima", "dinner", "cake", "first dance"],
    "muhurtham": ["muhurtham", "thali", "mangalsutra", "sindoor"],
    "anand karaj": ["anand karaj", "lavaan", "gurudwara"],
    "portrait": ["portrait", "solo", "single"],
    "couple": ["couple", "two people", "together", "dulhan-dulhan", "bride and groom"],
    "group": ["group", "crowd", "guests", "everyone", "family group"],
    "family": ["family", "parents", "relatives"],
    "bride": ["bride", "dulhan", "dulha soorma"],
    "groom": ["groom", "dulha", "raja"],
    "candid": ["candid", "natural", "unposed"],
    "smiling": ["smiling", "smile", "laughing", "happy", "joyful"],
    "sharp": ["sharp", "crisp", "in focus", "clear"],
    "blurry": ["blurry", "blur", "out of focus", "soft focus"],
    "eyes closed": ["eyes closed", "closed eyes", "blink", "blinking", "blinked"],
    "best": ["best", "top", "greatest", "portfolio", "strongest", "hero"],
    "dark": ["dark", "underexposed", "dim", "night"],
    "bright": ["bright", "overexposed", "blown out"],
    "favourite": ["favorite", "favourite", "picked", "hearted", "starred"],
    "rejected": ["rejected", "cull", "reject", "bad", "bin"],
    "unreviewed": ["unreviewed", "unsorted", "not rated", "unrated", "pending", "untouched"],
}

_WORD = re.compile(r"[a-zA-Z]+")
_RATING_RE = re.compile(
    r"(?:rated?|stars?)\s*([1-5])\s*(\+|plus|or more)?|([1-5])\s*(\+|plus|or more)?\s*-?\s*stars?",
    re.IGNORECASE,
)


def _tokens(query: str):
    return [t.lower() for t in _WORD.findall(query)]


def matched_concepts(query: str):
    q = " " + query.lower() + " "
    hits = {}
    for concept, aliases in SYNONYMS.items():
        for a in aliases:
            if " " + a + " " in q or a in _tokens(query):
                hits[concept] = a
                break
    return hits


def photo_text(photo: dict, ceremony_names=None) -> str:
    parts = [photo.get("caption") or ""]
    parts += photo.get("tags") or []
    if photo.get("person_labels"):
        parts.append(photo["person_labels"])
    if ceremony_names and photo.get("ceremony_id") in ceremony_names:
        parts.append(ceremony_names[photo["ceremony_id"]])
    return " ".join(parts).lower()


def search(photos, query: str, ceremony_names=None):
    """Return list of (photo, score) sorted best-first."""
    if not query or not query.strip():
        return [(p, 0.0) for p in photos]
    rating_match = _RATING_RE.search(query)
    concepts = matched_concepts(query)
    toks = [t for t in _tokens(query) if t not in ("the", "and", "with", "during", "of", "a", "an", "photos", "pictures", "shots", "images", "photo", "picture", "image", "show", "me", "want", "need", "find", "get")]

    scored = []
    for p in photos:
        score = 0.0
        haystack = photo_text(p, ceremony_names)
        scene = p.get("scene", "unsure")
        quality = p.get("quality", 0) or 0
        faces = p.get("faces", 0) or 0

        for concept in concepts:
            if concept == "outdoor":
                score += 6 if scene == "outdoor" else (-4 if scene == "indoor" else 0)
            elif concept == "indoor":
                score += 6 if scene == "indoor" else (-4 if scene == "outdoor" else 0)
            elif concept == "portrait":
                score += 4 if faces == 1 else 0
            elif concept == "couple":
                score += 4 if faces == 2 else 0
            elif concept == "group":
                score += 4 if faces >= 3 else 0
            elif concept == "sharp":
                score += 3 if quality >= 60 else -3
            elif concept == "blurry":
                score += 3 if (p.get("sharpness", 100) or 0) < 32 else -2
            elif concept == "eyes closed":
                score += 5 if (p.get("closed_eyes") or 0) > 0 else -3
            elif concept == "best":
                score += quality / 12.5
            elif concept == "dark":
                score += 4 if p.get("exposure") == "dark" else 0
            elif concept == "bright":
                score += 4 if p.get("exposure") == "bright" else 0
            elif concept == "favourite":
                score += 5 if p.get("favorite") else -5
            elif concept == "rejected":
                score += 5 if p.get("rejected") else -5
            elif concept == "unreviewed":
                score += 5 if not p.get("rating") and not p.get("favorite") and not p.get("rejected") else 0
            else:
                # ceremony / descriptive concept: match haystack + ceremony name
                score += 4 if concept in haystack else 0

        # free-text token overlap with captions/tags/ceremony
        for t in toks:
            if t in haystack:
                score += 1.5

        # star rating phrases like "5 star" / "rated 3+" / "3+ stars" (regex precompiled per query)
        m = rating_match
        if m:
            want = int(m.group(1) or m.group(3))
            if m.group(2) or m.group(4):
                score += 5 if (p.get("rating") or 0) >= want else -5
            else:
                score += 6 if (p.get("rating") or 0) == want else -6

        id_boost = quality / 100.0  # gentle tiebreak toward better shots
        scored.append((p, score + id_boost))

    scored.sort(key=lambda x: x[1], reverse=True)
    # keep anything with positive signal, or everything if nothing matched (better than empty screen)
    positive = [(p, s) for p, s in scored if s > 1.0]
    return positive if positive else scored
