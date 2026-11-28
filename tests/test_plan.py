"""Planning, normalisation of model output and candidate gathering."""

import unittest
from unittest import mock

from localscout import plan as planner

from support import FakeLlm


GOOD_PLAN = ('{"intent": "unit testing", "lang": "en", '
             '"queries": ["python unittest", "unittest assert methods"], '
             '"news": false, "answer_type": "howto"}')


class FallbackPlanTest(unittest.TestCase):
    def test_spanish_question_is_detected(self):
        self.assertEqual(planner.detect_lang("¿qué es la fotosíntesis?"), "es")

    def test_plain_ascii_question_defaults_to_english(self):
        self.assertEqual(planner.detect_lang("what is photosynthesis"), "en")

    def test_news_words_are_recognised(self):
        self.assertTrue(planner.looks_newsy("noticias de hoy"))
        self.assertFalse(planner.looks_newsy("how do hash tables work"))

    def test_fallback_plan_has_every_required_key(self):
        fallback = planner.fallback_plan("noticias de hoy")
        self.assertEqual(fallback["queries"], ["noticias de hoy"])
        self.assertTrue(fallback["news"])
        self.assertEqual(fallback["answer_type"], "news")
        for key in ("intent", "lang", "queries", "news", "answer_type"):
            self.assertIn(key, fallback)

    def test_forced_news_flag_overrides_the_heuristic(self):
        self.assertTrue(planner.fallback_plan("hash tables", True)["news"])


class NormaliseTest(unittest.TestCase):
    def test_queries_are_trimmed_and_capped(self):
        normalised = planner.normalise(
            {"queries": [" a ", "", "b", "c", "d"], "lang": "en"}, "q")
        self.assertEqual(normalised["queries"], ["a", "b", "c"])

    def test_missing_queries_fall_back_to_the_question(self):
        self.assertEqual(planner.normalise({}, "raw question")["queries"],
                         ["raw question"])

    def test_unknown_language_and_answer_type_are_replaced(self):
        normalised = planner.normalise({"lang": "fr", "answer_type": "poem"}, "q")
        self.assertIn(normalised["lang"], ("es", "en"))
        self.assertIn(normalised["answer_type"],
                      ("news", "definition", "comparison", "howto", "list",
                       "opinion", "factual", "other"))

    def test_non_dict_input_is_tolerated(self):
        self.assertEqual(planner.normalise(None, "q")["queries"], ["q"])

    def test_non_string_query_entries_are_dropped(self):
        normalised = planner.normalise({"queries": [1, None, "ok"]}, "q")
        self.assertEqual(normalised["queries"], ["ok"])


class PlanQueryTest(unittest.TestCase):
    def test_a_valid_model_plan_is_used(self):
        llm = FakeLlm([GOOD_PLAN])
        result = planner.plan_query(llm, "how do I use unittest")
        self.assertEqual(result["queries"], ["python unittest", "unittest assert methods"])
        self.assertEqual(result["answer_type"], "howto")
        self.assertEqual(len(llm.calls), 1)

    def test_garbage_output_falls_back_without_raising(self):
        llm = FakeLlm(["I am not JSON at all, sorry."])
        result = planner.plan_query(llm, "how do I use unittest")
        self.assertEqual(result["queries"], ["how do I use unittest"])

    def test_an_exception_falls_back_without_raising(self):
        llm = FakeLlm([RuntimeError("connection refused")])
        result = planner.plan_query(llm, "hash tables")
        self.assertEqual(result["queries"], ["hash tables"])
        self.assertEqual(result["lang"], "en")

    def test_json_wrapped_in_a_code_fence_is_accepted(self):
        llm = FakeLlm(["```json\n" + GOOD_PLAN + "\n```"])
        result = planner.plan_query(llm, "unittest")
        self.assertEqual(len(result["queries"]), 2)

    def test_a_plan_with_too_many_queries_is_capped(self):
        llm = FakeLlm(['{"lang": "en", "queries": ["a", "b", "c", "d", "e"], '
                       '"news": false, "answer_type": "other"}'])
        self.assertEqual(len(planner.plan_query(llm, "x")["queries"]), 3)


class GatherTest(unittest.TestCase):
    def setUp(self):
        from localscout import config

        self.cfg = config.Config()
        self.plan = planner.fallback_plan("python unittest")

    def _source(self, items):
        module = mock.Mock()
        module.search = mock.Mock(return_value=items)
        module.__name__ = "localscout.sources.bing"
        return module

    def test_results_from_sources_are_merged_and_ranked(self):
        first = self._source([{"title": "A", "url": "https://a.example/x",
                               "body": "", "date": "", "source": "", "kind": "web",
                               "rank": 0}])
        second = self._source([{"title": "B", "url": "https://b.example/y",
                                "body": "", "date": "", "source": "", "kind": "web",
                                "rank": 0}])
        with mock.patch.object(planner.sources, "enabled", return_value=[first, second]):
            found = planner.gather(self.plan, self.cfg)
        self.assertEqual({item["url"] for item in found},
                         {"https://a.example/x", "https://b.example/y"})

    def test_a_failing_source_does_not_abort_gathering(self):
        broken = mock.Mock()
        broken.search = mock.Mock(side_effect=RuntimeError("blocked"))
        broken.__name__ = "localscout.sources.ddg"
        working = self._source([{"title": "A", "url": "https://a.example/x",
                                 "body": "", "date": "", "source": "", "kind": "web",
                                 "rank": 0}])
        with mock.patch.object(planner.sources, "enabled", return_value=[broken, working]):
            found = planner.gather(self.plan, self.cfg)
        self.assertEqual([item["url"] for item in found], ["https://a.example/x"])

    def test_no_sources_yields_an_empty_list(self):
        with mock.patch.object(planner.sources, "enabled", return_value=[]):
            self.assertEqual(planner.gather(self.plan, self.cfg), [])

    def test_news_source_is_skipped_when_the_plan_is_not_news(self):
        gnews = self._source([])
        gnews.__name__ = "localscout.sources.gnews"
        bing = self._source([])
        bing.__name__ = "localscout.sources.bing"
        with mock.patch.object(planner.sources, "enabled", return_value=[gnews, bing]):
            planner.gather(self.plan, self.cfg)
        gnews.search.assert_not_called()
        bing.search.assert_called_once()


if __name__ == "__main__":
    unittest.main()
