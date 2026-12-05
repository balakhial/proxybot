import unittest

from app.services.proxy_service import calculate_proxy_score


class ProxyScoringTests(unittest.TestCase):
    def test_realistic_four_second_round_trip_can_meet_publish_threshold(self):
        score = calculate_proxy_score([4300.0, 4500.0], total_attempts=2)
        self.assertEqual(score, 71.4)
        self.assertGreaterEqual(score, 65)

    def test_partial_success_is_penalized(self):
        score = calculate_proxy_score([4400.0], total_attempts=2)
        self.assertEqual(score, 60.15)
        self.assertLess(score, 65)

    def test_slow_latency_is_penalized(self):
        score = calculate_proxy_score([9000.0, 9000.0], total_attempts=2)
        self.assertEqual(score, 41.5)

    def test_no_success_returns_zero(self):
        self.assertEqual(calculate_proxy_score([], total_attempts=2), 0.0)

    def test_invalid_attempt_count_returns_zero(self):
        self.assertEqual(calculate_proxy_score([100.0], total_attempts=0), 0.0)


if __name__ == "__main__":
    unittest.main()
