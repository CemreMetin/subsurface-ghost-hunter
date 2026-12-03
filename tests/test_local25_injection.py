import unittest

from benchmarks.local25_injection import run_benchmark


class TestLocal25Injection(unittest.TestCase):
    def test_strong_mid_size_disc_recovered_without_false_positives(self):
        res = run_benchmark(diameters=(120.0,), amplitude=8.0, sigma_px=30.0, epochs=3, n_per_diam=3, seed=7)
        self.assertEqual(res[120.0]["recovery"], 1.0)
        self.assertEqual(res[120.0]["fp_per_km2"], 0.0)


if __name__ == "__main__":
    unittest.main()
