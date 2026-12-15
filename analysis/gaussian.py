"""Shared recipe sampler and normalized Gaussian process for experiment selection."""

import numpy as np

MODEL_VERSION = 2


def sample_mixtures(rng, low, high, budget, size, *, exact=False):
    """Uniform by volume on the bounded simplex, including any balance component.

    Sample narrow intervals directly, then use a uniform simplex for the rest.
    The acceptance probability accounts for its remaining (d-1)-dimensional
    volume. Reflect around the upper bounds near a full mixture.
    """
    low, high = np.asarray(low, float), np.asarray(high, float)
    if (
        not np.isfinite(budget)
        or not np.isfinite([low, high]).all()
        or np.any(low < 0)
        or np.any(low > high)
        or low.sum() > budget + 1e-10
        or (exact and high.sum() < budget - 1e-10)
    ):
        raise ValueError("Stock bounds cannot satisfy the remaining mixture percentage")
    count = len(low)
    if not exact:
        low = np.append(low, 0)
        high = np.append(high, max(0.0, budget - low.sum()))
    widths = high - low
    order = np.argsort(widths)
    reflected = high.sum() - budget < budget - low.sum()
    mass = high.sum() - budget if reflected else budget - low.sum()
    if mass <= 0:
        return np.tile((high if reflected else low)[:count], (size, 1))
    # Choose the smallest proposal volume among box/simplex partitions.
    split = 0
    while (
        split < len(order) - 1
        and widths[order[split]] * (len(order) - split - 1) < mass
    ):
        split += 1
    direct, simplex = order[:split], order[split:]
    result = np.empty((size, len(low)))
    filled = 0
    for _ in range(128):
        n = max(256, 2 * (size - filled))
        trial = np.empty((n, len(low)))
        trial[:, direct] = rng.uniform(0, widths[direct], size=(n, split))
        left = mass - trial[:, direct].sum(axis=1)
        trial[:, simplex] = rng.dirichlet(np.ones(len(simplex)), n) * left[:, None]
        valid = (left >= 0) & (trial[:, simplex] <= widths[simplex]).all(axis=1)
        valid &= rng.random(n) < (np.maximum(left, 0) / mass) ** (len(simplex) - 1)
        accepted = trial[valid][: size - filled]
        result[filled : filled + len(accepted)] = accepted
        filled += len(accepted)
        if filled == size:
            points = high - result if reflected else low + result
            return np.clip(points, low, high)[:, :count]
    raise ValueError("Could not sample within the mixture bounds. Check stock limits.")


def repeat_variance(x, y):
    """Pooled within-setting variance using only exact replicate inputs."""
    _, groups, counts = np.unique(x, axis=0, return_inverse=True, return_counts=True)
    dof = len(y) - len(counts)
    if dof == 0:
        return 0.0
    groups = groups.ravel()
    centers = np.bincount(groups, weights=y) / counts
    return float(np.sum((y - centers[groups]) ** 2) / dof)


def posterior(x, y, candidates, *, version=MODEL_VERSION):
    """Normalized RBF posterior. Return latent uncertainty in target units."""
    if version not in (1, MODEL_VERSION):
        raise ValueError("Unknown campaign model version")
    candidates = np.asarray(candidates, dtype=float)
    if not len(x):
        return np.zeros(len(candidates)), np.ones(len(candidates))
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    scale = max(float(np.std(y)), abs(float(np.mean(y))) * 0.05, 1e-6)
    center = float(np.mean(y))

    def kernel(a, b):
        return np.exp(-0.5 * np.sum(((a[:, None, :] - b) / 0.25) ** 2, axis=2))

    variance = 1e-4
    if version == MODEL_VERSION:
        variance = max(variance, repeat_variance(x, (y - center) / scale))
    k = kernel(x, x) + np.eye(len(x)) * variance
    factor = np.linalg.cholesky(k)
    projected = np.linalg.solve(factor, kernel(x, candidates))
    mean = center + scale * projected.T @ np.linalg.solve(factor, (y - center) / scale)
    deviation = scale * np.sqrt(np.maximum(0, 1 - np.sum(projected**2, axis=0)))
    return mean, deviation
