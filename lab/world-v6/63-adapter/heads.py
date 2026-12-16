"""Output-only rank-two classifiers; the decoder is never updated."""
import hashlib
import sys
from pathlib import Path
import tempfile

import numpy as np

from corpus import LABELS, load

PREVIOUS = Path(__file__).resolve().parents[2] / 'world-v5' / '45-local'
sys.path.insert(0, str(PREVIOUS))
try:
    from lora import SHA05, fit as ordinary_fit
finally:
    sys.path.pop(0)


def difference(z, target, refused):
    """Gradient w.r.t. logits, ordered plain/contrast. The extra terms ignore class order."""
    p = np.exp(z - z.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    n = len(refused)
    grad = (p - np.eye(3)[target]) / (2 * n)
    rows = np.arange(1, 2 * n, 2)
    margin = z[rows, refused] - z[rows, target[rows]]
    # Numerically stable sigmoid even on saturated scores.
    slope = np.exp(-np.logaddexp(0, -margin)) / n
    grad[rows, refused] += slope
    grad[rows, target[rows]] -= slope
    gap = z[::2] - z[1::2]
    penalty = 0.30 * (gap - gap.mean(axis=1, keepdims=True)) / gap.size
    grad[::2] += penalty
    grad[1::2] -= penalty
    return grad


def paired_fit(x, z, target, refused):
    """AdamW parameters and initial values as in #45, swapping only the loss."""
    rng = np.random.default_rng(450)
    u = rng.normal(0, 0.01, (x.shape[1], 2))
    v = np.zeros((2, 3))
    m = [np.zeros_like(a) for a in (u, v)]
    s = [np.zeros_like(a) for a in (u, v)]
    for step in range(1, 161):
        grad = difference(z + (x @ u) @ v, target, refused)
        du, dv = x.T @ (grad @ v.T), (x @ u).T @ grad
        for i, (w, g) in enumerate(((u, du), (v, dv))):
            m[i] = 0.9 * m[i] + 0.1 * g
            s[i] = 0.999 * s[i] + 0.001 * g * g
            scaled = (m[i] / (1 - 0.9**step)) / (np.sqrt(s[i] / (1 - 0.999**step)) + 1e-8)
            w -= 0.008 * (scaled + 0.001 * w)
    return u, v


def fingerprint(weights):
    u, v = weights
    if u.shape != (896, 2) or v.shape != (2, 3):
        raise ValueError('invalid checkpoint rank or width')
    if any(a.dtype != np.float64 or not np.isfinite(a).all() for a in weights):
        raise ValueError('invalid checkpoint values')
    return hashlib.sha256(b''.join(a.astype('<f8').tobytes() for a in weights)).hexdigest()


def restore(path, expected):
    with np.load(path, allow_pickle=False) as data:
        weights = data['u'], data['v']
    if fingerprint(weights) != expected:
        raise ValueError('changed checkpoint')
    return weights


def fit_all(matrix, pairs):
    if matrix.shape != (2 * len(pairs), 899) or not np.isfinite(matrix).all() or not pairs:
        raise ValueError('bad training matrix')
    if len(set(pairs)) != len(pairs) or not set(pairs).issubset(load('train')):
        raise ValueError('unapproved or repeated training pair')
    x, z = matrix[:, 3:], matrix[:, :3]
    y = np.repeat([LABELS.index(p.want) for p in pairs], 2)
    refuse = np.array([LABELS.index(p.refuse) for p in pairs])
    if np.any(y[::2] == refuse):
        raise ValueError('contradictory target')
    with np.errstate(over='raise', invalid='raise', divide='raise'):
        models = {
            'rank2': ordinary_fit(x, z, y),
            'paired': paired_fit(x, z, y, refuse),
            'rotated': ordinary_fit(x, z, (y + 1) % 3),
        }
    # Score the read-back copy, never export checkpoints to the repository.
    with tempfile.TemporaryDirectory(prefix='motives63-') as folder:
        for name, weights in models.items():
            digest = fingerprint(weights)
            path = Path(folder) / (name + '.npz')
            np.savez(path, u=weights[0], v=weights[1])
            models[name] = restore(path, digest)
    return models


def classify(matrix, models):
    x, z = matrix[:, 3:], matrix[:, :3]
    logits = {'base': z}
    for name, (u, v) in models.items():
        logits[name] = z + (x @ u) @ v
    if any(not np.isfinite(scores).all() for scores in logits.values()):
        raise ValueError('non-finite score')
    return logits
