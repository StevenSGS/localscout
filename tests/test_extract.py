"""Body extraction with and without trafilatura, and the plain text fallback."""

import unittest
from unittest import mock

from localscout import extract

from support import fixture


class TrafilaturaAbsentTest(unittest.TestCase):
    def test_fallback_keeps_the_article_text(self):
        with mock.patch.object(extract, "trafilatura", None):
            text = extract.extract(fixture("article.html"))
        self.assertIn("unittest", text)
        self.assertGreater(len(text), 400)

    def test_scripts_and_navigation_are_dropped(self):
        markup = ("<html><body><nav>menu here</nav>"
                  "<article><p>Real body sentence.</p></article>"
                  "<script>var leak = 1;</script></body></html>")
        with mock.patch.object(extract, "trafilatura", None):
            text = extract.extract(markup)
        self.assertIn("Real body sentence.", text)
        self.assertNotIn("menu here", text)
        self.assertNotIn("var leak", text)

    def test_have_trafilatura_reflects_the_import(self):
        with mock.patch.object(extract, "trafilatura", None):
            self.assertFalse(extract.have_trafilatura())

    def test_empty_document_yields_an_empty_string(self):
        with mock.patch.object(extract, "trafilatura", None):
            self.assertEqual(extract.extract(""), "")


class TrafilaturaPresentTest(unittest.TestCase):
    def test_a_working_extractor_is_used_and_its_output_wins(self):
        fake = mock.Mock()
        fake.extract.return_value = "A long enough body. " * 20
        with mock.patch.object(extract, "trafilatura", fake):
            text = extract.extract("<html><body><p>ignored</p></body></html>",
                                   "https://example.org/a")
        fake.extract.assert_called_once()
        self.assertIn("A long enough body.", text)
        self.assertNotIn("ignored", text)

    def test_a_short_result_falls_through_to_the_fallback(self):
        fake = mock.Mock()
        fake.extract.return_value = "too short"
        with mock.patch.object(extract, "trafilatura", fake):
            text = extract.extract("<article><p>Fallback wins here.</p></article>")
        self.assertIn("Fallback wins here.", text)

    def test_an_exception_falls_through_to_the_fallback(self):
        fake = mock.Mock()
        fake.extract.side_effect = RuntimeError("boom")
        with mock.patch.object(extract, "trafilatura", fake):
            text = extract.extract("<article><p>Recovered text.</p></article>")
        self.assertIn("Recovered text.", text)

    def test_a_none_result_falls_through_to_the_fallback(self):
        fake = mock.Mock()
        fake.extract.return_value = None
        with mock.patch.object(extract, "trafilatura", fake):
            text = extract.extract("<main><p>Still readable.</p></main>")
        self.assertIn("Still readable.", text)


class ClipTest(unittest.TestCase):
    def test_short_text_is_untouched(self):
        self.assertEqual(extract.clip("short", 100), "short")

    def test_cut_happens_on_a_sentence_boundary(self):
        text = "First sentence. " * 20
        clipped = extract.clip(text, 60)
        self.assertTrue(clipped.startswith("First sentence."))
        self.assertTrue(clipped.endswith("[...]"))
        self.assertLessEqual(len(clipped), 80)

    def test_a_long_word_run_is_hard_cut(self):
        clipped = extract.clip("x" * 200, 50)
        self.assertTrue(clipped.endswith("[...]"))
        self.assertEqual(clipped.count("x"), 50)


class FetchTextTest(unittest.TestCase):
    def test_a_failed_download_returns_an_empty_string(self):
        from localscout.sources import _http

        with mock.patch.object(_http, "fetch", side_effect=_http.FetchError("down")):
            self.assertEqual(extract.fetch_text("https://example.org/a", timeout=1,
                                                max_bytes=10), "")

    def test_a_successful_download_is_extracted(self):
        from localscout.sources import _http

        body = b"<article><p>Downloaded body.</p></article>"
        with mock.patch.object(_http, "fetch", return_value=body):
            text = extract.fetch_text("https://example.org/a", timeout=1, max_bytes=10)
        self.assertIn("Downloaded body.", text)


if __name__ == "__main__":
    unittest.main()
