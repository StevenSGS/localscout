"""Selection, synthesis and the citation guard.

The invariants tested here are the point of the tool: only fetched sources can be
cited, and a model returning nonsense never breaks the pipeline.
"""

import unittest
from unittest import mock

from localscout import synthesize

from support import FakeLlm


def candidate(index, host="example.org", title="Title", date=""):
    return {"title": f"{title} {index}", "url": f"https://{host}/{index}",
            "body": f"snippet {index}", "date": date, "source": "",
            "kind": "web", "rank": index}


def with_content(source, text="body text"):
    item = dict(source)
    item["content"] = text
    return item


class SelectTest(unittest.TestCase):
    def test_everything_is_returned_when_the_pool_is_small(self):
        llm = FakeLlm([])
        pool = [candidate(i) for i in range(3)]
        self.assertEqual(synthesize.select(llm, pool, "q", 3), pool)
        self.assertEqual(llm.calls, [])

    def test_the_model_choice_is_honoured(self):
        llm = FakeLlm(['{"selected": [2, 0]}'])
        pool = [candidate(i) for i in range(5)]
        chosen = synthesize.select(llm, pool, "q", 2)
        self.assertEqual([item["url"] for item in chosen],
                         ["https://example.org/2", "https://example.org/0"])

    def test_out_of_range_indices_are_discarded(self):
        llm = FakeLlm(['{"selected": [99, -1, 1]}'])
        pool = [candidate(i) for i in range(3)]
        chosen = synthesize.select(llm, pool, "q", 2)
        self.assertEqual([item["url"] for item in chosen], ["https://example.org/1"])

    def test_duplicate_indices_are_collapsed(self):
        llm = FakeLlm(['{"selected": [0, 0, 1]}'])
        pool = [candidate(i) for i in range(3)]
        chosen = synthesize.select(llm, pool, "q", 2)
        self.assertEqual(len(chosen), 2)

    def test_garbage_falls_back_to_the_ranking(self):
        llm = FakeLlm(["not json"])
        pool = [candidate(i) for i in range(4)]
        chosen = synthesize.select(llm, pool, "q", 2)
        self.assertEqual([item["url"] for item in chosen],
                         ["https://example.org/0", "https://example.org/1"])

    def test_an_exception_falls_back_to_the_ranking(self):
        llm = FakeLlm([RuntimeError("down")])
        pool = [candidate(i) for i in range(4)]
        self.assertEqual(len(synthesize.select(llm, pool, "q", 2)), 2)

    def test_the_prompt_numbers_every_candidate(self):
        llm = FakeLlm(['{"selected": [0]}'])
        synthesize.select(llm, [candidate(i) for i in range(4)], "q", 1)
        prompt = llm.calls[0]["messages"][1]["content"]
        for index in range(4):
            self.assertIn(f"[{index}]", prompt)


class SynthesizeTest(unittest.TestCase):
    def setUp(self):
        self.sources = [with_content(candidate(i), f"content {i}") for i in range(3)]

    def test_the_model_receives_every_fetched_source(self):
        llm = FakeLlm(["[1] answer [2]"])
        synthesize.synthesize(llm, "question", self.sources)
        prompt = llm.calls[0]["messages"][1]["content"]
        for source in self.sources:
            self.assertIn(source["url"], prompt)
            self.assertIn(source["content"], prompt)

    def test_the_prompt_forbids_outside_facts(self):
        llm = FakeLlm(["text"])
        synthesize.synthesize(llm, "q", self.sources)
        system = llm.calls[0]["messages"][0]["content"]
        self.assertIn("only", system.lower())

    def test_sources_are_numbered_from_one(self):
        llm = FakeLlm(["text"])
        synthesize.synthesize(llm, "q", self.sources)
        prompt = llm.calls[0]["messages"][1]["content"]
        self.assertIn("[1]", prompt)
        self.assertIn("[3]", prompt)
        self.assertNotIn("[0]", prompt)

    def test_dates_are_included_when_present(self):
        dated = [with_content(candidate(0, date="2026-01-02"))]
        llm = FakeLlm(["text"])
        synthesize.synthesize(llm, "q", dated)
        self.assertIn("2026-01-02", llm.calls[0]["messages"][1]["content"])


class CitationTest(unittest.TestCase):
    def test_citations_are_collected_in_order_without_duplicates(self):
        answer = "one [1] two [3] three [1]"
        self.assertEqual(synthesize.cited_indices(answer, 3), [1, 3])

    def test_citations_beyond_the_source_count_are_dropped(self):
        self.assertEqual(synthesize.cited_indices("bad [7] good [2]", 3), [2])

    def test_zero_is_not_a_citation(self):
        self.assertEqual(synthesize.cited_indices("zero [0]", 3), [])

    def test_pruning_removes_only_invalid_citations(self):
        answer = "kept [1] removed [9] end"
        self.assertEqual(synthesize.prune_citations(answer, [candidate(0)]),
                         "kept [1] removed end")

    def test_pruning_leaves_a_clean_answer_alone(self):
        answer = "a [1] b [2]"
        sources = [candidate(0), candidate(1)]
        self.assertEqual(synthesize.prune_citations(answer, sources), answer)

    def test_no_sources_means_no_valid_citations(self):
        self.assertEqual(synthesize.prune_citations("x [1]", []), "x")


class ExtractiveTest(unittest.TestCase):
    def test_the_fallback_lists_sources_with_their_urls(self):
        sources = [with_content(candidate(0)), with_content(candidate(1))]
        text = synthesize.extractive("question", sources)
        self.assertIn("question", text)
        for source in sources:
            self.assertIn(source["url"], text)
            self.assertIn(source["title"], text)

    def test_the_fallback_never_invents_citations(self):
        text = synthesize.extractive("q", [with_content(candidate(0))])
        self.assertNotIn("[1]", text)

    def test_an_empty_source_list_still_produces_a_header(self):
        self.assertIn("question", synthesize.extractive("question", []))

    def test_snippets_are_used_when_no_content_was_fetched(self):
        source = candidate(0)
        source["body"] = "snippet only text"
        self.assertIn("snippet only text", synthesize.extractive("q", [source]))


class FetchTest(unittest.TestCase):
    def test_a_failed_fetch_keeps_the_snippet(self):
        from localscout import config

        cfg = config.Config()
        source = candidate(0)
        source["body"] = "fallback snippet"
        with mock.patch.object(synthesize.extract, "fetch_text", return_value=""):
            fetched = synthesize.fetch([source], cfg)
        self.assertEqual(fetched[0]["content"], "fallback snippet")

    def test_a_successful_fetch_is_clipped_and_stored(self):
        from localscout import config

        cfg = config.Config()
        with mock.patch.object(synthesize.extract, "fetch_text",
                               return_value="Long body. " * 500):
            fetched = synthesize.fetch([candidate(0)], cfg)
        self.assertLessEqual(len(fetched[0]["content"]), cfg.search.max_chars + 10)

    def test_the_input_dicts_are_not_mutated(self):
        from localscout import config

        source = candidate(0)
        with mock.patch.object(synthesize.extract, "fetch_text", return_value="text"):
            synthesize.fetch([source], config.Config())
        self.assertNotIn("content", source)


if __name__ == "__main__":
    unittest.main()
