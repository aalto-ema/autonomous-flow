"""One bounded Gaussian-process proposal for operator review."""

import numpy as np

from analysis.gaussian import posterior, sample_mixtures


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
    samples = sample_mixtures(rng, low, high, available, 1024)
    samples = np.vstack((low, samples))
    samples = np.unique(np.clip(np.floor(samples * 1e6) / 1e6, low, high), axis=0)
    if not observations:
        return samples[np.argmin(np.linalg.norm(samples - (low + high) / 2, axis=1))]
    x = np.asarray([row for row, _ in observations])

    y = np.asarray([value for _, value in observations])
    mean, deviation = posterior(x, y, samples)
    score = deviation if strategy == "explore" else mean + 1.5 * deviation
    repeated = np.any(
        np.all(np.isclose(samples[:, None, :], x, rtol=0, atol=1e-9), axis=2), axis=1
    )
    score[repeated] = -np.inf
    if not np.isfinite(score).any():
        raise ValueError("All candidate recipes have already been measured.")
    return samples[np.argmax(score)]
