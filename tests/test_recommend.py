import unittest

from pipeline.justwatch import app_url, is_included
from pipeline.recommend import Reasons, language_confidence, pick
from pipeline.taste import TasteModel


def offer(audio=(), subtitles=()):
    return {"audio": list(audio), "subtitles": list(subtitles)}


def details(maker, genre="Dramma", votes=1000, average=7.0):
    return {"title": maker, "makers": [maker], "cast": [], "genres": [genre], "keywords": [], "countries": ["US"], "language": "en",
            "year": 2000, "vote_average": average, "vote_count": votes, "recommended": []}


class LanguageTest(unittest.TestCase):
    def check(self, expected, language, given, default="probable"):
        self.assertEqual(language_confidence(language, given, default, ["it", "en"]), expected)

    def test_rules(self):
        self.check("verified", "en", offer(["en-US", "it"], ["it"]))
        self.check("verified", "ja", offer(["ja"], ["en"]))
        self.check(None, "ja", offer(["it"], ["it"]))
        self.check(None, "ja", offer(["ja"], ["de"]))
        self.check("unverified", "ja", offer(["ja"]))
        self.check("probable", "en", offer())
        self.check("unverified", "en", offer(), "unverified")
        self.check("verified", "it", offer(["it"]))
        self.check("probable", "it", offer(), "unverified")
        self.check("verified", "no", offer(["nb"], ["it"]))
        self.check("verified", "cn", offer(["yue"], ["en"]))


class ServiceTest(unittest.TestCase):
    def test_hbo_links_open_in_the_app(self):
        film, episode = "cac60c48-3202-4c9a-b7fc-acbdf4006924", "a4dae3b3-c9cd-436e-88b0-90b75ea91a55"
        base = "https://www.hbomax.com/it/en"
        self.assertEqual(app_url(f"{base}/movie/{film}"), f"https://play.hbomax.com/movie/{film}")
        self.assertEqual(app_url(f"{base}/movies/blade-runner/{film}"), f"https://play.hbomax.com/movie/{film}")
        self.assertEqual(app_url(f"{base}/show/{film}/s1/e1-pilot/{episode}"), f"https://play.hbomax.com/show/{film}")
        self.assertEqual(app_url("https://www.disneyplus.com/browse/x"), "https://www.disneyplus.com/browse/x")

    def test_media_types(self):
        self.assertFalse(is_included({"media_types": ["tv"]}, "movie"))
        self.assertTrue(is_included({"media_types": ["tv"]}, "tv"))
        self.assertTrue(is_included({}, "movie"))


class ModelTest(unittest.TestCase):
    def test_learns_preferred_makers_but_not_from_single_votes(self):
        samples = [(f"movie:{n}", details("Amato"), 9.0) for n in range(20)] + [(f"movie:{n}", details("Odiato"), 5.0) for n in range(20, 40)]
        samples.append(("movie:99", details("Unico"), 10.0))
        model = TasteModel().fit(samples)
        self.assertGreater(model.predict("movie:x", details("Amato")), model.predict("movie:x", details("Ignoto")))
        self.assertLess(model.predict("movie:x", details("Odiato")), model.predict("movie:x", details("Ignoto")))
        self.assertAlmostEqual(model.predict("movie:x", details("Unico")), model.predict("movie:x", details("Ignoto")))


class SelectionTest(unittest.TestCase):
    def test_watchlist_is_always_kept(self):
        items = [{"key": f"movie:{n}", "type": "movie", "rank": -n, "offers": [{"service": "A", "confidence": "verified"}]} for n in range(300)]
        kept = [item["key"] for item in pick(items, {"movie:299": {}})]
        self.assertEqual((len(kept), kept[0], kept[-1]), (151, "movie:0", "movie:299"))

    def test_reasons_cite_best_votes(self):
        rated = {"movie:1": {**details("Kubrick"), "title": "A"}, "movie:2": {**details("Kubrick"), "title": "B", "recommended": ["movie:3"]}}
        reasons = Reasons(rated, {"movie:1": {"rating": 7}, "movie:2": {"rating": 10}})
        self.assertEqual(reasons.explain("movie:3", details("Kubrick")), ["Di Kubrick: B (10), A (7)", "Simile a B (10)"])


if __name__ == "__main__":
    unittest.main()
