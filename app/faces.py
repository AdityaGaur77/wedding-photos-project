"""Face detection + recognition for ShaadiLens, fully local.

YuNet (face detection) + SFace (128-d face embeddings) via OpenCV DNN.
SFace same-person cosine threshold ≈ 0.363 (OpenCV reference value).
"""
import os

import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.environ.get("SHAADILENS_MODELS", os.path.join(BASE_DIR, "models"))
YUNET_PATH = os.path.join(MODEL_DIR, "face_detection_yunet_2023mar.onnx")
SFACE_PATH = os.path.join(MODEL_DIR, "face_recognition_sface_2021dec.onnx")
SAME_PERSON_COSINE = 0.363

_recognizer = None


def models_available() -> bool:
    return os.path.exists(YUNET_PATH) and os.path.exists(SFACE_PATH)


def _recognizer_singleton():
    global _recognizer
    if _recognizer is None:
        _recognizer = cv2.FaceRecognizerSF.create(SFACE_PATH, "")
    return _recognizer


def detect_and_embed(img_bgr) -> list[dict]:
    """Returns list of {x,y,w,h,score,embedding[128]} for each confident face."""
    h, w = img_bgr.shape[:2]
    detector = cv2.FaceDetectorYN.create(YUNET_PATH, "", (w, h), score_threshold=0.65, nms_threshold=0.3, top_k=5000)
    _, results = detector.detect(img_bgr)
    if results is None:
        return []
    rec = _recognizer_singleton()
    faces = []
    for row in results:
        x, y, fw, fh = (int(round(v)) for v in row[:4])
        fw, fh = max(fw, 8), max(fh, 8)
        x = max(0, min(x, w - 1)); y = max(0, min(y, h - 1))
        aligned = rec.alignCrop(img_bgr, row)
        emb = rec.feature(aligned).flatten().astype(np.float32)
        norm = np.linalg.norm(emb)
        if norm > 0:
            emb = emb / norm
        faces.append({"x": x, "y": y, "w": fw, "h": fh,
                      "score": float(row[14]),
                      "embedding": emb.tolist()})
    return faces


def cluster_embeddings(embeddings: list[np.ndarray]) -> list[int]:
    """Greedy union-find clustering on cosine similarity. Returns cluster index per embedding."""
    n = len(embeddings)
    parent = list(range(n))

    def find(i):
        root = i
        while parent[root] != root:
            root = parent[root]
        while parent[i] != root:
            parent[i], i = root, parent[i]
        return root

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    if n == 0:
        return []
    mat = np.stack(embeddings)
    BLOCK = 256
    for start in range(0, n, BLOCK):
        block = mat[start:start + BLOCK]  # (b, d)
        sims = block @ mat.T              # (b, n)
        rows, cols = np.where(sims > SAME_PERSON_COSINE)
        for r, c in zip(rows, cols):
            i, j = start + int(r), int(c)
            if i < j:
                union(i, j)
    roots = [find(i) for i in range(n)]
    remap = {}
    out = []
    for root in roots:
        if root not in remap:
            remap[root] = len(remap)
        out.append(remap[root])
    return out
