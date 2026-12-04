"""One bounded Gaussian-process proposal for operator review."""

import numpy as np


def propose(bounds, available, observations, *, seed=0, strategy="maximize"):
    """Rank feasible candidates by upper confidence bound or posterior deviation."""
    if strategy not in ("maximize", "explore"):
        raise ValueError(f"Unknown proposal strategy: {strategy!r}")
    bounds = np.asarray(bounds, dtype=float)
    low, high = bounds.T
    if (
        not np.all(np.isfinite(bounds))
        or np.any(low < 0)
        or np.any(high > 1)
        or np.any(high < low)
    ):
        raise ValueError("Each stock needs ordered fraction limits between 0 and 1.")
    if low.sum() > available + 1e-10:
        raise ValueError("Lower bounds plus fixed fractions exceed 100%.")
    rng = np.random.default_rng(seed)
    # Sample feasible points even when the allowed simplex is very small.
    samples = rng.uniform(low, high, size=(1024, len(low)))
    span = samples - low
    scale = np.minimum(
        1, max(0, available - low.sum()) / np.maximum(span.sum(axis=1), 1e-15)
    )
    samples = np.vstack((low, low + span * scale[:, None]))
    samples = np.unique(np.floor(samples * 1e6 + 1e-9) / 1e6, axis=0)
    if not observations:
        return samples[np.argmin(np.linalg.norm(samples - (low + high) / 2, axis=1))]
    x = np.asarray([row for row, _ in observations])

    def covariance(a, b):
        return np.exp(-0.5 * np.sum(((a[:, None, :] - b) / 0.2) ** 2, axis=2))

    kernel = covariance(x, x)
    kernel.flat[:: len(x) + 1] += 1e-5
    factor = np.linalg.cholesky(kernel)
    cross = covariance(x, samples)
    projected = np.linalg.solve(factor, cross)
    deviation = np.sqrt(np.maximum(0, 1 - np.sum(projected**2, axis=0)))
    score = deviation
    if strategy == "maximize":
        y = np.asarray([value for _, value in observations])
        mean = projected.T @ np.linalg.solve(factor, (y - y.mean()) / (y.std() or 1))
        score = mean + 1.5 * deviation
    score[cross.max(axis=0) > 1 - 1e-12] = -np.inf
    if not np.isfinite(score).any():
        raise ValueError("All candidate recipes have already been measured.")
    return samples[np.argmax(score)]
