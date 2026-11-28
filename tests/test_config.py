"""Configuration defaults, file parsing and precedence."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from localscout import config as cfg


class DefaultsTest(unittest.TestCase):
    def test_the_api_base_is_generic_and_loopback(self):
        self.assertEqual(cfg.LlmConfig().api_base, "http://127.0.0.1:8080/v1")

    def test_limits_are_finite(self):
        search = cfg.SearchConfig()
        self.assertGreater(search.fetch_timeout, 0)
        self.assertGreater(search.max_bytes, 0)
        self.assertGreater(search.scan, 0)
        self.assertGreater(search.max_sources, 0)

    def test_every_source_is_enabled_by_default(self):
        self.assertEqual(set(cfg.SourcesConfig().enabled), set(cfg.SOURCE_NAMES))

    def test_a_missing_file_yields_defaults_and_no_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            loaded = cfg.load(Path(tmp) / "absent.toml")
        self.assertIsNone(loaded.path)
        self.assertEqual(loaded.llm.api_base, "http://127.0.0.1:8080/v1")


class ParsingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.toml"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        self.path.write_text(text, encoding="utf-8")
        return self.path

    def test_values_are_read_from_the_file(self):
        path = self.write("""
[llm]
api_base = "http://127.0.0.1:9999/v1"
model = "another"
timeout = 30

[search]
max_sources = 5
lang = "es"
""")
        loaded = cfg.load(path)
        self.assertEqual(loaded.llm.api_base, "http://127.0.0.1:9999/v1")
        self.assertEqual(loaded.llm.timeout, 30.0)
        self.assertEqual(loaded.search.max_sources, 5)
        self.assertEqual(loaded.search.lang, "es")
        self.assertEqual(loaded.path, path)

    def test_unknown_section_is_an_error(self):
        path = self.write("[nonsense]\nx = 1\n")
        with self.assertRaises(cfg.ConfigError):
            cfg.load(path)

    def test_unknown_key_is_an_error(self):
        path = self.write("[search]\nmax_source = 3\n")
        with self.assertRaises(cfg.ConfigError):
            cfg.load(path)

    def test_broken_toml_is_an_error(self):
        path = self.write("[search]\nmax_sources = \n")
        with self.assertRaises(cfg.ConfigError):
            cfg.load(path)

    def test_sources_may_be_restricted_by_a_list(self):
        path = self.write('[sources]\nenabled = ["bing", "wikipedia"]\n')
        self.assertEqual(cfg.load(path).sources.enabled, ("bing", "wikipedia"))

    def test_an_unknown_source_is_rejected(self):
        path = self.write('[sources]\nenabled = ["bing", "altavista"]\n')
        with self.assertRaises(cfg.ConfigError):
            cfg.load(path)

    def test_integers_are_coerced(self):
        path = self.write("[search]\nscan = 4\n")
        self.assertEqual(cfg.load(path).search.scan, 4)


class EnvironmentTest(unittest.TestCase):
    def test_environment_overrides_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text('[llm]\nmodel = "from-file"\n', encoding="utf-8")
            with mock.patch.dict(os.environ, {"LOCALSCOUT_LLM_MODEL": "from-env"}):
                loaded = cfg.load(path)
        self.assertEqual(loaded.llm.model, "from-env")

    def test_a_flag_override_wins_over_the_environment(self):
        with mock.patch.dict(os.environ, {"LOCALSCOUT_LLM_MODEL": "from-env"}):
            loaded = cfg.load(Path("/nonexistent/localscout.toml"))
            loaded = loaded.with_overrides(llm__model="from-flag")
        self.assertEqual(loaded.llm.model, "from-flag")

    def test_empty_environment_values_are_ignored(self):
        with mock.patch.dict(os.environ, {"LOCALSCOUT_SEARCH_MAX_SOURCES": ""}):
            loaded = cfg.load(Path("/nonexistent/localscout.toml"))
        self.assertEqual(loaded.search.max_sources, 3)

    def test_an_override_of_an_unknown_key_is_an_error(self):
        with self.assertRaises(cfg.ConfigError):
            cfg.Config().with_overrides(llm__nonsense=1)

    def test_none_overrides_are_skipped(self):
        self.assertEqual(cfg.Config().with_overrides(llm__model=None).llm.model,
                         cfg.LlmConfig().model)


class ExampleFileTest(unittest.TestCase):
    def test_the_example_file_loads_cleanly(self):
        example = Path(__file__).resolve().parent.parent / "config" / "example.toml"
        self.assertTrue(example.is_file())
        loaded = cfg.load(example)
        self.assertEqual(loaded.llm.api_base, "http://127.0.0.1:8080/v1")


if __name__ == "__main__":
    unittest.main()
