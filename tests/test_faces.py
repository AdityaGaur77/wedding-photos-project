import numpy as np

from app import faces


def test_models_available():
    assert faces.models_available()


def _unit(v):
    v = np.array(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def test_cluster_two_people():
    rng = np.random.default_rng(11)
    base_a = rng.normal(size=128).astype(np.float32)
    base_b = rng.normal(size=128).astype(np.float32)
    embs = []
    for _ in range(4):
        e = base_a + rng.normal(scale=0.03, size=128).astype(np.float32)
        embs.append(e / np.linalg.norm(e))
    for _ in range(3):
        e = base_b + rng.normal(scale=0.03, size=128).astype(np.float32)
        embs.append(e / np.linalg.norm(e))
    assign = faces.cluster_embeddings(embs)
    # everyone in group A shares a label, everyone in group B shares one, and they differ
    a_labels = set(assign[:4])
    b_labels = set(assign[4:])
    assert len(a_labels) == 1
    assert len(b_labels) == 1
    assert a_labels != b_labels


def test_cluster_all_distinct():
    rng = np.random.default_rng(23)
    embs = []
    for _ in range(5):
        e = rng.normal(size=128).astype(np.float32)
        embs.append(e / np.linalg.norm(e))
    assign = faces.cluster_embeddings(embs)
    assert len(set(assign)) == 5


def test_detect_no_crash_on_flat_image():
    import numpy as np
    img = np.full((240, 240, 3), 128, dtype=np.uint8)
    out = faces.detect_and_embed(img)
    assert isinstance(out, list)
