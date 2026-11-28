"""The pipeline end to end with a fake model: citations stay inside the sources."""

import json
import unittest
from unittest import mock

from localscout import cli, config, synthesize

from support import FakeLlm


def source(index, host="example.org"):
    return {"title": f"Title {index}", "url": f"https://{host}/{index}",
            "body": f"snippet {index}", "date": "", "source": "",
            "kind": "web", "rank": index}


PLAN = ('{"intent": "q", "lang": "en", "queries": ["q"], '
        '"news": false, "answer_type": "other"}')


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.sources = [source(i) for i in range(3)]
        self.patches = [
            mock.patch.object(cli, "load_config", return_value=config.Config()),
            mock.patch.object(cli.Llm, "available", return_value=True),
            mock.patch.object(cli.planner, "gather", return_value=self.sources),
            mock.patch.object(cli.synthesize, "fetch",
                              side_effect=lambda items, _cfg, **_kw: items),
        ]
        for patch in self.patches:
            patch.start()
        quiet = mock.patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def run_cli(self, replies, *argv):
        with mock.patch.object(cli, "Llm", return_value=FakeLlm(replies)):
            return cli.main(list(argv))

    def test_a_model_answer_is_printed_and_cited(self):
        with mock.patch("builtins.print") as printer:
            code = self.run_cli([PLAN, "Answer [1]."], "--json", "question")
        self.assertEqual(code, 0)
        self.assertIn("Answer", json.loads(printer.call_args[0][0])["answer"])

    def test_citations_outside_the_fetched_set_are_removed(self):
        with mock.patch.object(cli, "Llm",
                               return_value=FakeLlm([PLAN, "Real [1] fake [9]"])):
            with mock.patch("builtins.print") as printer:
                cli.main(["--json", "question"])
        payload = json.loads(printer.call_args[0][0])
        self.assertIn("[1]", payload["answer"])
        self.assertNotIn("[9]", payload["answer"])
        self.assertEqual(payload["mode"], "model")

    def test_a_model_that_writes_garbage_still_returns_results(self):
        with mock.patch.object(cli, "Llm", return_value=FakeLlm(["", ""])):
            with mock.patch("builtins.print") as printer:
                code = cli.main(["--json", "question"])
        self.assertEqual(code, 0)
        payload = json.loads(printer.call_args[0][0])
        self.assertEqual(payload["mode"], "extractive")
        self.assertEqual(len(payload["sources"]), 3)

    def test_a_model_error_during_synthesis_falls_back(self):
        llm = FakeLlm([PLAN, RuntimeError("timeout")])
        with mock.patch.object(cli, "Llm", return_value=llm):
            with mock.patch("builtins.print") as printer:
                code = cli.main(["--json", "question"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(printer.call_args[0][0])["mode"], "extractive")

    def test_no_llm_never_calls_the_model(self):
        llm = FakeLlm([PLAN])
        with mock.patch.object(cli, "Llm", return_value=llm):
            with mock.patch("builtins.print") as printer:
                code = cli.main(["--no-llm", "--json", "question"])
        self.assertEqual(code, 0)
        self.assertEqual(llm.calls, [])
        self.assertEqual(json.loads(printer.call_args[0][0])["mode"], "extractive")

    def test_no_results_exits_three(self):
        with mock.patch.object(cli.planner, "gather", return_value=[]):
            with mock.patch("builtins.print"):
                self.assertEqual(self.run_cli([PLAN], "--json", "question"), 3)

    def test_the_json_payload_has_the_documented_keys(self):
        with mock.patch.object(cli, "Llm",
                               return_value=FakeLlm([PLAN, "A [1]"])):
            with mock.patch("builtins.print") as printer:
                cli.main(["--json", "question"])
        payload = json.loads(printer.call_args[0][0])
        for key in ("query", "answer", "mode", "plan", "sources", "usage",
                    "timings", "total_seconds"):
            self.assertIn(key, payload)
        self.assertTrue(all("cited" in item for item in payload["sources"]))

    def test_fast_limits_the_number_of_sources(self):
        seen = {}

        def capture(items, cfg, **_kw):
            seen["max_sources"] = cfg.search.max_sources
            return items

        with mock.patch.object(cli.synthesize, "fetch", side_effect=capture):
            with mock.patch.object(cli, "Llm", return_value=FakeLlm([PLAN])):
                cli.main(["--fast", "--no-llm", "--json", "question"])
        self.assertLessEqual(seen["max_sources"], 2)

    def test_an_unknown_source_name_exits_two(self):
        with mock.patch.object(cli, "Llm", return_value=FakeLlm([])):
            self.assertEqual(cli.main(["--source", "altavista", "question"]), 2)

    def test_an_empty_query_exits_two(self):
        self.assertEqual(cli.main(["   "]), 2)


class CitationGuardTest(unittest.TestCase):
    """The guard itself, with no CLI involved."""

    def test_pruning_keeps_the_source_count_as_the_upper_bound(self):
        answer = "[1] [2] [3]"
        self.assertEqual(synthesize.prune_citations(answer, [source(0)]), "[1]")

    def test_the_extractive_answer_cites_nothing(self):
        answer = synthesize.extractive("q", [source(0), source(1)])
        self.assertEqual(synthesize.cited_indices(answer, 2), [])


if __name__ == "__main__":
    unittest.main()
