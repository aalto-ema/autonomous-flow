import unittest

import numpy as np

from analysis.gaussian import posterior, repeat_variance, sample_mixtures
from analysis.campaigns import rank_candidates


class ModelTests(unittest.TestCase):
    def test_uniform_triangle_with_balance_and_fixed_total(self):
        for exact in (False, True):
            d = 3 if exact else 2
            values = sample_mixtures(
                np.random.default_rng(42),
                np.zeros(d),
                np.ones(d),
                1.0,
                20000,
                exact=exact,
            )
            self.assertTrue(np.all(values >= 0))
            np.testing.assert_allclose(values.mean(axis=0), 1 / 3, atol=0.008)
            np.testing.assert_allclose(values.var(axis=0), 1 / 18, atol=0.003)
            if exact:
                np.testing.assert_allclose(values.sum(axis=1), 1)
            else:
                self.assertTrue(np.all(values.sum(axis=1) < 1))

    def test_tight_limits_and_degenerate_regions(self):
        low = np.array([0.1, 0.35, 0.1, 0.1])
        high = np.array([0.1, 0.3500001, 0.2, 0.3])
        for total in (low.sum(), 0.651, 0.75, 0.94999, high.sum()):
            x = sample_mixtures(
                np.random.default_rng(27), low, high, total, 1024, exact=True
            )
            self.assertTrue(np.all((x >= low) & (x <= high)))
            np.testing.assert_allclose(x.sum(axis=1), total)
        with self.assertRaises(ValueError):
            sample_mixtures(np.random.default_rng(), low, high, 1.0, 1, exact=True)

    def test_pooled_variance_and_legacy_noise(self):
        x = np.array([[0.0], [0.0], [1.0], [1.0], [0.5]])
        y = np.array([1.0, 3.0, 1.0, 5.0, 12.0])
        self.assertAlmostEqual(repeat_variance(x, y), 5.0)
        _, old = posterior(x, y, x, version=1)
        _, new = posterior(x, y, x)
        self.assertTrue(np.all(new > old))
        np.testing.assert_allclose(
            posterior(x[1:3], y[1:3], x), posterior(x[1:3], y[1:3], x, version=1)
        )

    def test_legacy_seed_uses_old_sampler(self):
        variables = [dict(key="fraction:1", low=0.0, high=1.0)]
        args = dict(seed=17, mode="balanced", initial=True, fraction_budget=0.8)
        old = rank_candidates(variables, [], version=1, **args)
        rng = np.random.default_rng(17)
        rng.uniform(size=512)
        self.assertAlmostEqual(old[0][0][0], rng.uniform(0, 0.8))
        self.assertNotEqual(old, rank_candidates(variables, [], **args))
