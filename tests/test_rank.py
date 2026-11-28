"""URL normalisation, scoring, Bing redirect decoding and de-duplication."""

import unittest

from localscout import rank

from support import fixture


class NormaliseTest(unittest.TestCase):
    def test_tracking_parameters_are_dropped(self):
        url = "https://example.org/a?utm_source=x&utm_medium=y&id=7&fbclid=z"
        self.assertEqual(rank.norm_url(url), "https://example.org/a?id=7")

    def test_fragment_and_trailing_slash_are_dropped(self):
        self.assertEqual(rank.norm_url("https://example.org/a/#part"),
                         "https://example.org/a")

    def test_protocol_relative_url_gets_https(self):
        self.assertEqual(rank.norm_url("//example.org/x"), "https://example.org/x")

    def test_query_order_is_preserved_not_sorted(self):
        url = "https://example.org/s?b=2&a=1"
        self.assertEqual(rank.norm_url(url), "https://example.org/s?b=2&a=1")

    def test_empty_and_relative_urls_produce_nothing(self):
        for value in ("", "   ", "/only/path", "mailto:x@example.org"):
            self.assertEqual(rank.norm_url(value), "", value)


class DomainTest(unittest.TestCase):
    def test_www_prefix_is_stripped(self):
        self.assertEqual(rank.domain_of("https://www.example.org/a"), "example.org")

    def test_invalid_url_has_no_domain(self):
        self.assertEqual(rank.domain_of("not a url"), "")


class DecodeBingTest(unittest.TestCase):
    URL = ("https://www.bing.com/ck/a?!&&p=c5123016aa474ebebba6737c31b2c9f4a6e633a13"
           "c6278f518d8e4a6241bcb89JmltdHM9MTc5NTczNzYwMA&ptn=3&ver=2&hsh=4"
           "&fclid=2974bbd1-f469-6b47-3693-a3cff5956a35"
           "&u=a1aHR0cHM6Ly9nZW9tZXRyeWRhc2guaW8vc2VhcmNo&ntb=1")

    def test_real_bing_redirect_is_decoded(self):
        self.assertEqual(rank.decode_bing(self.URL),
                         "https://geometrydash.io/search")

    def test_plain_url_is_returned_untouched(self):
        self.assertEqual(rank.decode_bing("https://example.org/x"),
                         "https://example.org/x")

    def test_payload_without_a1_prefix_is_returned_untouched(self):
        url = "https://www.bing.com/ck/a?u=zzz"
        self.assertEqual(rank.decode_bing(url), url)

    def test_prefix_matches_the_fixture(self):
        markup = fixture("bing.html")
        self.assertIn("/ck/a", markup)
        decoded = [rank.decode_bing(url) for url in _bing_hrefs(markup)]
        self.assertTrue(any(url.startswith("https://") for url in decoded))
        self.assertFalse(any("bing.com/ck/a" in url for url in decoded))


def _bing_hrefs(markup):
    from localscout.sources import _html

    root = _html.parse(markup)
    out = []
    for item in root.find_all("li", "b_algo"):
        heading = item.find("h2")
        anchor = heading.find("a") if heading is not None else None
        if anchor is not None:
            out.append(anchor.attrs.get("href", ""))
    return out


class ScoreTest(unittest.TestCase):
    def candidate(self, url, title="", body="", kind="web", position=0):
        return {"url": url, "title": title, "body": body, "kind": kind,
                "date": "", "rank": position}

    def test_junk_domains_are_rejected(self):
        for url in ("https://www.pinterest.com/x", "https://tiktok.com/x",
                    "https://facebook.com/x", "not-a-url"):
            self.assertLess(rank.score(self.candidate(url), "x", False), 0, url)

    def test_trusted_domain_outranks_unknown_one(self):
        trusted = rank.score(self.candidate("https://www.reuters.com/a", "x"), "x", False)
        unknown = rank.score(self.candidate("https://blog.example/a", "x"), "x", False)
        self.assertGreater(trusted, unknown)

    def test_title_matches_raise_the_score(self):
        hit = rank.score(self.candidate("https://example.org/a", "python testing"), "python testing", False)
        miss = rank.score(self.candidate("https://example.org/a", "unrelated"), "python testing", False)
        self.assertGreater(hit, miss)

    def test_news_candidates_gain_weight_only_in_news_mode(self):
        item = self.candidate("https://example.org/a", "x", kind="news")
        self.assertGreater(rank.score(item, "x", True), rank.score(item, "x", False))

    def test_language_mismatch_on_wikipedia_is_penalised(self):
        same = self.candidate("https://es.wikipedia.org/wiki/A", "x")
        other = self.candidate("https://de.wikipedia.org/wiki/A", "x")
        self.assertGreater(rank.score(same, "x", False, "es"),
                           rank.score(other, "x", False, "es"))


class RankTest(unittest.TestCase):
    def test_duplicates_collapse_after_normalisation(self):
        items = [
            {"url": "https://example.org/a?utm_source=1", "title": "A", "body": "", "rank": 0},
            {"url": "https://example.org/a/", "title": "A again", "body": "", "rank": 1},
        ]
        ranked = rank.rank(items, "a", news=False)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["url"], "https://example.org/a")

    def test_per_host_cap_is_enforced(self):
        items = [{"url": f"https://example.org/p{i}", "title": "T", "body": "",
                  "rank": i} for i in range(5)]
        ranked = rank.rank(items, "t", news=False, per_host=2)
        self.assertEqual(len(ranked), 2)

    def test_limit_is_respected_and_order_is_descending(self):
        items = [
            {"url": "https://reuters.com/a", "title": "python", "body": "python", "rank": 0},
            {"url": "https://blog.example/b", "title": "other", "body": "", "rank": 3},
            {"url": "https://nasa.gov/c", "title": "python", "body": "python", "rank": 1},
        ]
        ranked = rank.rank(items, "python", news=False, limit=2)
        self.assertEqual(len(ranked), 2)
        self.assertEqual(ranked[0]["url"], "https://nasa.gov/c")

    def test_ranking_does_not_mutate_the_input(self):
        item = {"url": "https://example.org/a?utm_source=x", "title": "A", "body": "", "rank": 0}
        rank.rank([item], "a", news=False)
        self.assertEqual(item["url"], "https://example.org/a?utm_source=x")

    def test_non_http_urls_are_skipped(self):
        items = [{"url": "ftp://example.org/a", "title": "A", "body": "", "rank": 0},
                 {"url": "https://example.org/b", "title": "B", "body": "", "rank": 1}]
        ranked = rank.rank(items, "a", news=False)
        self.assertEqual([item["url"] for item in ranked], ["https://example.org/b"])


if __name__ == "__main__":
    unittest.main()
