import numpy as np

from app.main import _hamming_pairs_within


def test_first16bits_only_difference_pair_found():
    hashes = np.array([0x8000000000000000, 0x0000000000000000, 0xFFFFFFFFFFFFFFFF],
                      dtype=np.uint64)
    pairs = _hamming_pairs_within(hashes, 5)
    assert (0, 1, 1) in pairs


def test_pairs_respect_max_distance():
    hashes = np.array([0x00, 0x01, 0x03, 0x07, 0x0F], dtype=np.uint64)
    pairs = _hamming_pairs_within(hashes, 1)
    assert (0, 1, 1) in pairs
    assert (1, 2, 1) in pairs
    assert (0, 2, 2) not in pairs
