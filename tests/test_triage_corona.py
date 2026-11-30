import math
import unittest

from triage import corona_url


class TestCoronaUrl(unittest.TestCase):
    def test_web_mercator_centre_and_zoom(self):
        url = corona_url(0.0, 0.0)
        self.assertTrue(url.endswith("#center=0,0&zoom=15"))

    def test_known_point_round_trips(self):
        lat, lon = 37.9, 34.5
        x, y = (float(v) for v in corona_url(lat, lon).split("center=")[1].split("&")[0].split(","))
        r = 6378137.0
        self.assertAlmostEqual(math.degrees(x / r), lon, places=4)
        self.assertAlmostEqual(math.degrees(2 * math.atan(math.exp(y / r)) - math.pi / 2), lat, places=4)


if __name__ == "__main__":
    unittest.main()
