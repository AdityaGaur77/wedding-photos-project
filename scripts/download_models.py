"""Download the YuNet (detection) and SFace (recognition) ONNX models.

Models live in opencv_zoo under Git LFS. We resolve LFS hrefs via the batch API
(no GitHub auth needed) and verify SHA-256 against the LFS pointers.

Usage:  py -3.11 scripts/download_models.py
Tries urllib first (stdlib); falls back to requests when the network intercepts TLS.
"""
import hashlib
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST_DIR = os.path.join(BASE_DIR, "models")

OBJECTS = [
    ("face_detection_yunet_2023mar.onnx",
     "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232589),
    ("face_recognition_sface_2021dec.onnx",
     "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", 38696353),
]
LFS_BATCH = "https://github.com/opencv/opencv_zoo.git/info/lfs/objects/batch"
HEADERS = {"Accept": "application/vnd.git-lfs+json",
           "Content-Type": "application/vnd.git-lfs+json"}


def _via_urllib(url, payload):
    import urllib.request
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={**HEADERS, "Content-Type": "application/vnd.git-lfs+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _via_requests(url, payload):
    import requests
    r = requests.post(url, json=payload, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def _resolve():
    payload = {"operation": "download", "transfers": ["basic"],
               "objects": [{"oid": oid, "size": size} for _, oid, size in OBJECTS]}
    try:
        data = _via_urllib(LFS_BATCH, payload)
        print("resolved via urllib")
        return data
    except Exception as e:
        print(f"urllib failed ({e}); trying requests…")
        return _via_requests(LFS_BATCH, payload)


def _download(href, dest, sha256):
    try:
        import urllib.request
        with urllib.request.urlopen(href, timeout=600) as r, open(dest, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except Exception as urllib_error:
        print(f"urllib download failed ({urllib_error}); trying requests…")
        import requests
        with requests.get(href, timeout=600, stream=True) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
    with open(dest, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return digest


def main():
    os.makedirs(DEST_DIR, exist_ok=True)
    print("Resolving LFS URLs…")
    data = _resolve()
    hrefs = {obj["oid"]: obj["actions"]["download"]["href"] for obj in data["objects"]}

    ok = True
    for filename, oid, size in OBJECTS:
        dest = os.path.join(DEST_DIR, filename)
        if os.path.exists(dest):
            with open(dest, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() == oid:
                    print(f"already present: {filename}")
                    continue
        print(f"downloading {filename} ({size / 1e6:.1f} MB)…")
        digest = _download(hrefs[oid], dest, oid)
        match = digest == oid
        ok = ok and match
        print(("OK" if match else "SHA-256 MISMATCH"), "->", dest)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
