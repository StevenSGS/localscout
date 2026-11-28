"""Each source parser against a captured response. No network is used."""

import unittest

from localscout import config
from localscout.sources import bing, ddg, gnews, wikipedia

from support import fixture


class BingParserTest(unittest.TestCase):
    def setUp(self):
        self.items = bing.parse_results(fixture("bing.html"), 10)

    def test_results_are_found(self):
        self.assertGreaterEqual(len(self.items), 5)

    def test_records_have_the_shared_shape(self):
        for item in self.items:
            self.assertEqual(set(item),
                             {"title", "url", "body", "date", "source", "kind", "rank"})
            self.assertEqual(item["kind"], "web")

    def test_redirect_urls_are_already_unwrapped(self):
        for item in self.items:
            self.assertTrue(item["url"].startswith("http"), item["url"])
            self.assertNotIn("bing.com/ck/a", item["url"])

    def test_titles_and_snippets_are_clean(self):
        first = self.items[0]
        self.assertIn("Python", first["title"])
        self.assertNotIn("<strong>", first["title"])
        self.assertTrue(first["body"])

    def test_limit_is_respected(self):
        self.assertEqual(len(bing.parse_results(fixture("bing.html"), 2)), 2)

    def test_garbage_markup_yields_no_results(self):
        self.assertEqual(bing.parse_results("<html><body>nope</body></html>", 5), [])


class DuckDuckGoParserTest(unittest.TestCase):
    def setUp(self):
        self.items = ddg.parse_lite(fixture("ddg_lite.html"), 10)

    def test_results_are_found(self):
        self.assertGreaterEqual(len(self.items), 5)

    def test_snippets_are_attached_to_the_right_result(self):
        for item in self.items:
            self.assertTrue(item["body"], item["url"])
            self.assertNotIn("<b>", item["body"])

    def test_unittest_documentation_is_among_the_hits(self):
        urls = [item["url"] for item in self.items]
        self.assertIn("https://docs.python.org/3/library/unittest.html", urls)

    def test_limit_is_respected(self):
        self.assertEqual(len(ddg.parse_lite(fixture("ddg_lite.html"), 3)), 3)

    def test_redirect_wrapper_is_unwrapped(self):
        wrapped = ("https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpage"
                   "&rut=abc")
        self.assertEqual(ddg._unwrap(wrapped), "https://example.org/page")

    def test_empty_page_yields_no_results(self):
        self.assertEqual(ddg.parse_lite("", 5), [])


class GoogleNewsParserTest(unittest.TestCase):
    def setUp(self):
        self.items = gnews.parse_rss(fixture("gnews.xml"), 10)

    def test_items_are_found(self):
        self.assertGreaterEqual(len(self.items), 3)

    def test_items_are_marked_as_news_with_a_date_and_publisher(self):
        for item in self.items:
            self.assertEqual(item["kind"], "news")
            self.assertTrue(item["date"])
            self.assertTrue(item["source"])
            self.assertTrue(item["url"].startswith("https://"))

    def test_limit_is_respected(self):
        self.assertEqual(len(gnews.parse_rss(fixture("gnews.xml"), 2)), 2)

    def test_invalid_xml_yields_no_results(self):
        self.assertEqual(gnews.parse_rss("not xml", 5), [])

    def test_locale_table_covers_both_languages(self):
        self.assertEqual(set(gnews.LOCALES), {"es", "en"})


class WikipediaParserTest(unittest.TestCase):
    def test_search_hits_are_parsed(self):
        hits = wikipedia.parse_search(fixture("wikipedia_search.json"))
        self.assertTrue(hits)
        for hit in hits:
            self.assertIn("title", hit)
            self.assertNotIn('title="', hit["title"])

    def test_extract_text_is_parsed(self):
        text = wikipedia.parse_extract(fixture("wikipedia_extract.json"))
        self.assertTrue(text.startswith("Web scraping"), text[:60])

    def test_page_url_is_quoted(self):
        self.assertEqual(wikipedia.page_url("en", "Web scraping"),
                         "https://en.wikipedia.org/wiki/Web_scraping")

    def test_invalid_json_yields_nothing(self):
        self.assertEqual(wikipedia.parse_search("{"), [])
        self.assertEqual(wikipedia.parse_extract("{"), "")


class SourceContractTest(unittest.TestCase):
    """Every registered source exposes the same callable interface."""

    def test_all_sources_expose_search(self):
        from localscout.sources import REGISTRY

        for name, module in REGISTRY.items():
            self.assertTrue(callable(module.search), name)

    def test_enabled_filters_by_name(self):
        from localscout.sources import enabled

        modules = enabled(("bing",))
        self.assertEqual([module.__name__ for module in modules],
                         ["localscout.sources.bing"])

    def test_unknown_names_are_ignored_by_enabled(self):
        from localscout.sources import enabled

        self.assertEqual(enabled(("nowhere",)), [])

    def test_language_defaults_are_valid_for_wikipedia(self):
        cfg = config.Config()
        self.assertIn(cfg.search.lang, ("auto", "es", "en"))
        self.assertEqual(wikipedia.LANG_PREFIXES.get("es"), "es")


if __name__ == "__main__":
    unittest.main()
