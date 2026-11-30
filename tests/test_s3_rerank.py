import unittest

from benchmarks.s3_rerank import evaluate, rank_sum_order


class TestS3(unittest.TestCase):
    def test_rank_sum_promotes_spectrally_strong_candidate(self):
        # candidate 2 is third by prominence but first by spectral score -> moves up
        order = rank_sum_order([9.0, 8.0, 7.0, 1.0], [0.0, 0.1, 5.0, 0.2])
        self.assertEqual(order[0], 2)

    def test_nan_spectral_does_not_win(self):
        order = rank_sum_order([5.0, 4.0], [float("nan"), 1.0])
        self.assertEqual(order, [0, 1])

    def test_evaluate_counts_hits_within_k(self):
        cands = [{"lat": 38.0, "lon": 34.0}, {"lat": 38.5, "lon": 34.5}]
        hits, ranks = evaluate([1, 0], cands, [{"lat": 38.0, "lon": 34.0}], k=1)
        self.assertEqual((hits, ranks), (0, [0.5]))


if __name__ == "__main__":
    unittest.main()
