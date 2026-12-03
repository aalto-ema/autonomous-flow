"""Reduce display density while preserving extrema in acquisition order."""

import numpy as np


def display_points(x, y, limit=10000):
    if len(x) <= limit:
        return x, y
    width = (len(x) + limit // 2 - 2) // (limit // 2 - 1)
    values = np.asarray(y)
    count = len(values) // width
    buckets = values[: count * width].reshape(count, width)
    starts = np.arange(count) * width
    indices = [
        starts + buckets.argmin(axis=1),
        starts + buckets.argmax(axis=1),
        [0, len(x) - 1],
    ]
    tail = values[count * width :]
    if tail.size:
        indices.append(count * width + np.array([tail.argmin(), tail.argmax()]))
    keep = np.unique(np.concatenate(indices))
    return np.asarray(x)[keep], values[keep]
