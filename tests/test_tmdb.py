import io
import unittest
from unittest.mock import patch

from pipeline.tmdb import TmdbClient


class ClientTest(unittest.TestCase):
    def test_rate_request(self):
        with patch("pipeline.tmdb.read_setting", return_value="token"), patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = io.BytesIO(b'{"success": true}')
            TmdbClient("abc").rate("tv:2", 7)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.full_url, "https://api.themoviedb.org/3/tv/2/rating?session_id=abc")
        self.assertEqual(request.data, b'{"value": 7}')

    def test_rated_reads_every_page(self):
        pages = {
            ("movies", 1): {"total_pages": 2, "results": [{"id": 1, "rating": 8.0}]},
            ("movies", 2): {"total_pages": 2, "results": [{"id": 2, "rating": 7.0}]},
            ("tv", 1): {"total_pages": 1, "results": [{"id": 1, "rating": 9.0}]},
        }
        with patch("pipeline.tmdb.read_setting", return_value="token"), patch.object(
            TmdbClient, "get", side_effect=lambda path, page: pages[path.rsplit("/", 1)[1], page]
        ):
            self.assertEqual(TmdbClient("abc").rated(1), {"movie:1": 8.0, "movie:2": 7.0, "tv:1": 9.0})


if __name__ == "__main__":
    unittest.main()
