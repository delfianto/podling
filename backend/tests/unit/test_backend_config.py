"""Hermetic unit tests for layered TOML backend configuration and naming rules."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from podling.core.config import GatewayConfig
from podling.core.errors import ConfigurationError
from podling.core.settings import (
    NamingConfig,
    derive_lora_name,
    derive_trigger,
    load_backend_config,
)
from podling.core.settings import main as settings_main
from podling.domains.prep import BatchPrepJobs
from podling.domains.training.presets import suggest_lora_name


class BackendConfigTests(unittest.TestCase):
    def test_defaults_and_example_toml_match_schema(self) -> None:
        example_path = Path(__file__).resolve().parents[2] / "config.example.toml"
        cfg = load_backend_config(example_path, environ={})
        defaults = load_backend_config(environ={})
        self.assertEqual(
            cfg.model_dump(exclude={"config_source"}),
            defaults.model_dump(exclude={"config_source"}),
        )
        self.assertEqual(cfg.paths.prep_detector_model, "")
        self.assertEqual(cfg.naming.lora_pattern, "{family}_{dataset}")
        self.assertEqual(cfg.naming.trigger_regex, r"^[^_]+_(.+)$")
        self.assertEqual(cfg.naming.trigger_group, 1)

    def test_partial_toml_override_and_env_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            toml_path = Path(tmp) / "config.toml"
            toml_path.write_text(
                "[paths]\n"
                'datasets_root = "/toml/datasets"\n'
                'originals_root = "/toml/originals"\n'
                'prep_detector_model = "/toml/det.onnx"\n'
                "[server]\n"
                'upstream_url = "http://127.0.0.1:19999"\n'
                "webui_port = 9091\n"
                "[captioning]\n"
                'config_path = "/toml/presets.yaml"\n'
                'caption_url = "http://127.0.0.1:8090"\n'
                "[prep]\n"
                "backup_originals = false\n"
                "workers = 4\n"
                "[naming]\n"
                'lora_pattern = "{family}_{dataset}_v1"\n'
                'trigger_regex = "^(?:igo|of)_(.+)$"\n',
                encoding="utf-8",
            )
            cfg = load_backend_config(
                toml_path,
                environ={
                    "FIZGIG_DATASETS_ROOT": "/env/datasets",
                    "FIZGIG_WEBUI_PORT": "9092",
                },
            )
            self.assertEqual(cfg.config_source, str(toml_path.resolve()))
            self.assertEqual(cfg.paths.datasets_root, "/env/datasets")
            self.assertEqual(cfg.paths.originals_root, "/toml/originals")
            self.assertEqual(cfg.paths.prep_detector_model, "/toml/det.onnx")
            self.assertEqual(cfg.server.upstream_url, "http://127.0.0.1:19999")
            self.assertEqual(cfg.server.webui_port, 9092)
            self.assertEqual(cfg.captioning.caption_url, "http://127.0.0.1:8090")
            self.assertFalse(cfg.prep.backup_originals)
            self.assertEqual(cfg.prep.workers, 4)
            self.assertEqual(cfg.naming.lora_pattern, "{family}_{dataset}_v1")
            self.assertEqual(cfg.naming.trigger_regex, "^(?:igo|of)_(.+)$")

            gw = GatewayConfig.from_env({"PODLING_CONFIG": str(toml_path)})
            self.assertEqual(gw.upstream_url, "http://127.0.0.1:19999")
            self.assertEqual(gw.port, 9091)
            self.assertIsNotNone(gw.caption)
            assert gw.caption is not None
            self.assertEqual(gw.caption.caption_url, "http://127.0.0.1:8090")

    def test_invalid_toml_keys_regex_and_placeholders_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cases = (
                ("extra.toml", "[unknown]\nfoo = 1\n", "Invalid config"),
                (
                    "bad_regex.toml",
                    '[naming]\ntrigger_regex = "([unclosed"\n',
                    "trigger_regex",
                ),
                (
                    "bad_group.toml",
                    '[naming]\ntrigger_regex = "^[^_]+_.+$"\ntrigger_group = 1\n',
                    "trigger_group",
                ),
                (
                    "bad_lora_ph.toml",
                    '[naming]\nlora_pattern = "{family}_{oops}"\n',
                    "unknown placeholder",
                ),
                (
                    "bad_trig_ph.toml",
                    '[naming]\ntrigger_template = "{bad}"\n',
                    "unknown placeholder",
                ),
                ("syntax.toml", "not = [valid toml", "Failed to parse"),
            )
            for name, content, msg in cases:
                path = Path(tmp) / name
                path.write_text(content, encoding="utf-8")
                with (
                    self.subTest(name=name),
                    self.assertRaisesRegex(ConfigurationError, msg),
                ):
                    load_backend_config(path, environ={})

        with self.assertRaisesRegex(ConfigurationError, "not found"):
            load_backend_config(Path("/nonexistent/podling/config.toml"), environ={})

    def test_naming_and_trigger_derivation(self) -> None:
        default_naming = NamingConfig()
        self.assertEqual(
            derive_lora_name("igo_kheren_natanya", "krea2", default_naming),
            "krea2_igo_kheren_natanya",
        )
        self.assertEqual(
            derive_trigger("igo_kheren_natanya", default_naming),
            "kheren_natanya",
        )
        self.assertEqual(
            derive_trigger("/datasets/igo_kheren_natanya/", default_naming),
            "kheren_natanya",
        )
        # Falls back to full dataset name when regex does not match
        self.assertEqual(derive_trigger("alice", default_naming), "alice")
        self.assertEqual(
            derive_lora_name("alice", "krea2", default_naming), "krea2_alice"
        )

        custom = NamingConfig(
            lora_pattern="{family}_{trigger}_v2",
            trigger_regex=r"^(?:igo|of)_(.+)$",
            trigger_template="ohwx_{match}",
        )
        self.assertEqual(derive_trigger("of_meridee", custom), "ohwx_meridee")
        self.assertEqual(
            derive_lora_name("of_meridee", "krea2", custom),
            "krea2_ohwx_meridee_v2",
        )
        self.assertEqual(derive_trigger("misc_char", custom), "misc_char")

        disabled = NamingConfig(trigger_regex="")
        self.assertEqual(
            derive_trigger("igo_kheren_natanya", disabled), "igo_kheren_natanya"
        )

        with tempfile.NamedTemporaryFile(
            suffix=".toml", mode="w", encoding="utf-8"
        ) as cfg_file:
            cfg_file.write(
                '[naming]\nlora_pattern = "{family}_{dataset}"\ntrigger_regex = "^[^_]+_(.+)$"\n'
            )
            cfg_file.flush()
            with patch.dict(os.environ, {"PODLING_CONFIG": cfg_file.name}, clear=True):
                self.assertEqual(
                    suggest_lora_name("igo_kheren_natanya", "krea2"),
                    "krea2_igo_kheren_natanya",
                )

    def test_explicit_environ_ignores_local_config_file_discovery(self) -> None:
        cfg = load_backend_config(environ={})
        self.assertIsNone(cfg.config_source)
        self.assertEqual(cfg.paths.datasets_root, "/datasets")
        self.assertEqual(cfg.paths.prep_detector_model, "")

    def test_prep_detector_defaults_to_unconfigured_without_hardcoded_path(
        self,
    ) -> None:
        with (
            tempfile.NamedTemporaryFile(
                suffix=".toml", mode="w", encoding="utf-8"
            ) as empty_cfg,
            patch.dict(os.environ, {"PODLING_CONFIG": empty_cfg.name}, clear=True),
        ):
            jobs = BatchPrepJobs()
            self.assertIsNone(jobs._resolve_detector_path())
            self.assertFalse(jobs.detector_available())

    def test_cli_preview_prints_derived_names(self) -> None:
        with tempfile.NamedTemporaryFile(
            suffix=".toml", mode="w", encoding="utf-8"
        ) as empty_cfg:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = settings_main(
                    [
                        "--config",
                        empty_cfg.name,
                        "--dataset",
                        "igo_kheren_natanya",
                        "--family",
                        "krea2",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["lora_name"], "krea2_igo_kheren_natanya")
            self.assertEqual(payload["trigger"], "kheren_natanya")
