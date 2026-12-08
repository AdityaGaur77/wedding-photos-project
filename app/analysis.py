"""Local (offline) photo analysis for ShaadiLens.

Uses OpenCV + NumPy + Pillow only — no cloud required:
  * scene classification  : indoor / outdoor / unsure (sky & foliage ratios, brightness)
  * sharpness             : variance of the Laplacian
  * exposure              : mean brightness bucket
  * faces                 : Haar cascades (+ smile detection)
  * colour palette        : quantised dominant colours
  * perceptual hash       : dHash for near-duplicate detection
  * quality score         : 0-100 blend of sharpness, exposure, contrast, faces, resolution
"""
import re

import cv2
import numpy as np
from PIL import Image, ImageOps

try:  # iPhone HEIC support when pillow-heif is installed
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass

_FACE_CASCADE = None
_SMILE_CASCADE = None
_EYE_CASCADE = None


def eye_cascade():
    global _EYE_CASCADE
    if _EYE_CASCADE is None:
        _EYE_CASCADE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")
    return _EYE_CASCADE


def _cascades():
    global _FACE_CASCADE, _SMILE_CASCADE
    if _FACE_CASCADE is None:
        _FACE_CASCADE = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        _SMILE_CASCADE = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_smile.xml"
        )
    return _FACE_CASCADE, _SMILE_CASCADE


def camera_body(img: Image.Image) -> str:
    """Make + model only, e.g. 'Canon EOS R5'. Identifies one camera for clock offsets and bursts."""
    try:
        exif = img.getexif()
        make = str(exif.get(271) or "").strip()
        model = str(exif.get(272) or "").strip()
        if make and model.lower().startswith(make.lower()):
            return model
        return (make + " " + model).strip()
    except Exception:
        return ""


def count_closed_eyes(gray_full: np.ndarray, faces, eye_cascade, scale: float) -> int:
    """Faces where the eye detector finds no open eye. faces are boxes on an image that is
    `scale` times smaller than gray_full. Faces under 60px at full size are skipped: too
    small to judge. shortcut: Haar heuristic (sunglasses and profiles also read as closed);
    upgrade to an eye-landmark model if false flags annoy users."""
    closed = 0
    for (x, y, fw, fh) in faces:
        X, Y, W, H = (int(v * scale) for v in (x, y, fw, fh))
        if W < 60:
            continue
        upper = gray_full[Y + H // 5:Y + int(H * 0.6), X:X + W]
        if upper.size == 0:
            continue
        upper = cv2.resize(upper, (160, max(1, int(160 * upper.shape[0] / upper.shape[1]))))
        eyes = eye_cascade.detectMultiScale(upper, scaleFactor=1.1, minNeighbors=6, minSize=(18, 18))
        if len(eyes) == 0:
            closed += 1
    return closed


def camera_info(img: Image.Image):
    """Compact EXIF camera string, e.g. 'Canon EOS R5 · 35mm · f/1.8 · ISO400 · 1/250s'."""
    try:
        exif = img.getexif()
        camera = camera_body(img) or None

        def rat(tag, ifd):
            try:
                v = ifd.get(tag)
                if v is None:
                    return None
                if isinstance(v, (tuple, list)) and len(v) == 2:
                    num, den = v
                    return float(num) / float(den) if den else None
                return float(v)
            except Exception:
                return None

        iso = fnum = focal = expo = None
        try:
            ifd = exif.get_ifd(0x8769)
            iso = ifd.get(34855)
            fnum = rat(37378, ifd)
            focal = rat(37386, ifd)
            expo = rat(33434, ifd)
        except Exception:
            pass
        parts = [camera] if camera else []
        if focal:
            parts.append(f"{focal:.0f}mm")
        if fnum:
            parts.append(f"f/{fnum:g}")
        if iso:
            parts.append(f"ISO{iso}")
        if expo:
            parts.append(f"1/{round(1 / expo)}s" if expo < 1 else f"{expo:g}s")
        return " · ".join(parts)
    except Exception:
        return ""


def exif_taken_at(img: Image.Image):
    """Extract DateTimeOriginal (or DateTime) from EXIF; returns 'YYYY-MM-DDTHH:MM:SS' or None."""
    try:
        exif = img.getexif()
        raw = None
        try:
            ifd = exif.get_ifd(0x8769)  # EXIF IFD
            raw = ifd.get(36867) or ifd.get(36868)
        except Exception:
            pass
        if not raw:
            raw = exif.get(306)
        if not raw:
            return None
        raw = str(raw).strip()
        m = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})[T ](\d{2}):(\d{2}):(\d{2})", raw)
        if not m:
            return None
        return "{}-{}-{}T{}:{}:{}".format(*m.groups())
    except Exception:
        return None


def dhash(img: Image.Image, size: int = 8) -> str:
    """64-bit difference hash, returned as hex string."""
    small = ImageOps.grayscale(img).resize((size + 1, size), Image.LANCZOS)
    px = np.asarray(small, dtype=np.int16)
    diff = px[:, 1:] > px[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(b)
    return format(bits, "016x")


def hamming(h1: str, h2: str) -> int:
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except Exception:
        return 999


def _dominant_palette(rgb_small: Image.Image, n: int = 5):
    try:
        q = rgb_small.quantize(colors=n, method=Image.MEDIANCUT).convert("RGB")
        counts = q.getcolors(maxcolors=n * 4)
        if not counts:
            return []
        counts.sort(reverse=True)
        return ["#%02x%02x%02x" % tuple(c[1]) for c in counts[:n]]
    except Exception:
        return []


def detect_faces(gray_u8: np.ndarray):
    """Haar face boxes on the 512px grayscale working copy."""
    return _cascades()[0].detectMultiScale(gray_u8, scaleFactor=1.15, minNeighbors=6, minSize=(28, 28))


def check_closed_eyes(path: str) -> int:
    """Closed-eye count for a photo analysed before this check existed."""
    img = ImageOps.exif_transpose(Image.open(path))
    small = img.copy()
    small.thumbnail((512, 512))
    faces = detect_faces(np.asarray(small.convert("L"), dtype=np.uint8))
    if not len(faces):
        return 0
    big = img.copy()
    big.thumbnail((1600, 1600))
    return count_closed_eyes(np.asarray(big.convert("L")), faces, eye_cascade(), big.size[0] / small.size[0])


def analyze_image(path: str, thumb_out: str = None) -> dict:
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    width, height = img.size
    taken_at = exif_taken_at(img)
    cam = camera_info(img)

    small = img.copy()
    small.thumbnail((512, 512))
    rgb_small = small.convert("RGB")
    gray = np.asarray(small.convert("L"), dtype=np.float32)
    gray_u8 = gray.astype(np.uint8)

    # --- sharpness (variance of Laplacian) ---
    lap_var = float(cv2.Laplacian(gray_u8, cv2.CV_64F).var())
    sharp_score = float(np.clip(lap_var / 3.0, 2, 100))  # ~300+ variance => 100

    # --- exposure / contrast ---
    brightness = float(gray.mean())
    contrast = float(gray.std())
    if brightness < 62:
        exposure = "dark"
    elif brightness > 205:
        exposure = "bright"
    else:
        exposure = "ok"
    exp_score = 100 - min(70, abs(brightness - 128) * 0.85) - (15 if contrast < 22 else 0)
    exp_score = float(np.clip(exp_score, 5, 100))
    contrast_score = float(np.clip(contrast / 0.62, 5, 100))  # std ~62 => 100

    # --- scene classification ---
    arr = np.asarray(rgb_small, dtype=np.int32)
    h, w, _ = arr.shape
    top = arr[: max(1, h // 2)]
    r, g, b = top[..., 0], top[..., 1], top[..., 2]
    sky = float(((b > 118) & (b > r + 22) & (b >= g - 12)).mean())
    allpx = arr.reshape(-1, 3)
    fr, fg, fb = allpx[:, 0], allpx[:, 1], allpx[:, 2]
    green = float(((fg > fr + 8) & (fg > fb + 4) & (fg > 55)).mean())
    outdoor_strength = sky * 3.2 + green * 1.4
    if outdoor_strength > 0.42:
        scene, conf = "outdoor", min(0.95, 0.55 + outdoor_strength / 2)
    elif outdoor_strength < 0.10:
        scene, conf = "indoor", min(0.9, 0.55 + (0.10 - outdoor_strength) * 4)
    else:
        scene, conf = "unsure", 0.4

    # --- faces & smiles ---
    _, smile_cascade = _cascades()
    faces_detected = detect_faces(gray_u8)
    faces_count = int(len(faces_detected))
    smiling = 0
    for (x, y, fw, fh) in faces_detected:
        roi = gray_u8[y:y + fh, x:x + fw]
        smiles = smile_cascade.detectMultiScale(
            roi, scaleFactor=1.5, minNeighbors=18, minSize=(int(fw * 0.28), int(fh * 0.18))
        )
        if len(smiles):
            smiling += 1

    # --- closed eyes: judged on a 1600px copy, the 512px one is too small for eyes ---
    closed_eyes = 0
    if faces_count:
        big = img.copy()
        big.thumbnail((1600, 1600))
        closed_eyes = count_closed_eyes(np.asarray(big.convert("L")), faces_detected, eye_cascade(),
                                        big.size[0] / small.size[0])

    # --- palette & hash ---
    palette = _dominant_palette(rgb_small, 5)
    phash = dhash(rgb_small)
    if thumb_out:
        try:
            t = img.copy()
            t.thumbnail((640, 640))
            t.convert("RGB").save(thumb_out, "JPEG", quality=80, optimize=True)
        except Exception:
            pass

    # --- quality score (0-100) ---
    face_bonus = min(14, faces_count * 6)
    res_score = float(np.clip((width * height) / (4000 * 3000) * 100, 20, 100))
    quality = (
        0.44 * sharp_score
        + 0.22 * exp_score
        + 0.12 * contrast_score
        + 0.12 * res_score
        + face_bonus
        - (10 if closed_eyes else 0)
    )
    quality = float(np.clip(quality, 0, 100))

    # --- auto tags ---
    tags = set()
    tags.add(scene)
    if faces_count == 0:
        tags.add("no people")
    elif faces_count == 1:
        tags.add("portrait")
        tags.add("solo")
    elif faces_count == 2:
        tags.add("couple")
    elif faces_count <= 5:
        tags.add("small group")
    else:
        tags.add("group")
        tags.add("crowd")
    if closed_eyes:
        tags.add("eyes closed")
    if smiling:
        tags.add("smiling")
        tags.add("candid")
    if exposure == "dark":
        tags.add("underexposed")
    elif exposure == "bright":
        tags.add("overexposed")
    if sharp_score >= 62:
        tags.add("sharp")
    elif sharp_score < 32:
        tags.add("blurry")
    if brightness > 190 and scene == "outdoor":
        tags.add("sunny")

    return {
        "width": width,
        "height": height,
        "taken_at": taken_at,
        "camera_info": cam,
        "camera_body": camera_body(img),
        "closed_eyes": closed_eyes,
        "scene": scene,
        "scene_confidence": round(conf, 2),
        "sharpness": round(sharp_score, 1),
        "exposure": exposure,
        "brightness": round(brightness, 1),
        "contrast": round(contrast, 1),
        "faces": faces_count,
        "smiling_faces": smiling,
        "quality": round(quality, 1),
        "phash": phash,
        "palette": palette,
        "tags": sorted(tags),
    }
