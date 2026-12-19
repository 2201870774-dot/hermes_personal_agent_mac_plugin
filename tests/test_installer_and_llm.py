"""Offline tests for configurable background LLM resolver and first-run auto-installer."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from shared import llm
import installer


class TestBackgroundLLMResolver(unittest.TestCase):
    def test_custom_openai_compatible_and_no_thinking_field(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".env").write_text(
                'PELIANE_BG_API_BASE="https://api.openai.com/v1"\n'
                'PELIANE_BG_API_KEY="test-key-123"\n'
                'PELIANE_BG_MODEL="gpt-4o-mini"\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                cfg = llm.resolve_bg_llm(home)
            self.assertIsNotNone(cfg)
            self.assertEqual(cfg["url"], "https://api.openai.com/v1/chat/completions")
            self.assertEqual(cfg["model"], "gpt-4o-mini")
            self.assertFalse(cfg["is_deepseek"])
            payload = llm.build_payload(cfg, messages=[{"role": "user", "content": "hi"}], max_tokens=64, json_mode=True)
            self.assertNotIn("thinking", payload)
            self.assertEqual(payload["response_format"], {"type": "json_object"})

    def test_local_ollama_loopback_allows_empty_key(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".env").write_text(
                'PELIANE_BG_API_BASE="http://127.0.0.1:11434/v1"\n'
                'PELIANE_BG_MODEL="qwen2.5:7b"\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                cfg = llm.resolve_bg_llm(home)
            self.assertIsNotNone(cfg)
            self.assertEqual(cfg["url"], "http://127.0.0.1:11434/v1/chat/completions")
            self.assertEqual(cfg["key"], "local")
            self.assertEqual(cfg["model"], "qwen2.5:7b")

    def test_local_only_mode_disables_api_calls(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".env").write_text(
                'DEEPSEEK_API_KEY="should-not-be-used"\n'
                'PELIANE_BG_MODE="local"\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                self.assertIsNone(llm.resolve_bg_llm(home))

    def test_deepseek_backwards_compatible_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".env").write_text('DEEPSEEK_API_KEY="ds-key"\n', encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                cfg = llm.resolve_bg_llm(home)
            self.assertIsNotNone(cfg)
            self.assertEqual(cfg["url"], "https://api.deepseek.com/chat/completions")
            self.assertEqual(cfg["model"], "deepseek-flash")
            self.assertTrue(cfg["is_deepseek"])
            payload = llm.build_payload(cfg, messages=[], max_tokens=64)
            self.assertEqual(payload["thinking"], {"type": "disabled"})


class TestFirstRunInstaller(unittest.TestCase):
    def test_attach_mode_preserves_user_model_soul_and_databases(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "existing-hermes"
            (home / "plugin-data/peliane-memory").mkdir(parents=True)
            db_sentinel = home / "plugin-data/peliane-memory/notes.db"
            db_sentinel.write_bytes(b"USER_MEMORY_DATA")
            (home / "SOUL.md").write_text("# My Custom Persona\n", encoding="utf-8")
            (home / "config.yaml").write_text(
                yaml.safe_dump({"model": {"provider": "anthropic", "model": "claude-sonnet"}}),
                encoding="utf-8",
            )
            cfg_path = Path(td) / "app-config.json"

            st0 = installer.install_status(home, payload_dir=ROOT, config_path=cfg_path)
            self.assertTrue(st0["needs_install"])

            res = installer.install_apply(
                {
                    "mode": "attach",
                    "target_home": str(home),
                    "enable_dual_brain": False,
                    "bg_mode": "local",
                    "init_soul": True,
                },
                payload_dir=ROOT,
                config_path=cfg_path,
                persist_app_config=True,
            )
            self.assertTrue(res["ok"])
            # Databases and custom SOUL.md must be 100% untouched
            self.assertEqual(db_sentinel.read_bytes(), b"USER_MEMORY_DATA")
            self.assertEqual((home / "SOUL.md").read_text(encoding="utf-8"), "# My Custom Persona\n")
            # User's primary model preserved; dual-brain router NOT forced on
            cfg = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
            self.assertEqual(cfg["model"]["provider"], "anthropic")
            self.assertIn("peliane-growth", cfg["plugins"]["enabled"])
            self.assertNotIn("deepseek-astra", cfg["plugins"]["enabled"])
            # Local-only bg LLM written cleanly
            self.assertIn('PELIANE_BG_MODE="local"', (home / ".env").read_text(encoding="utf-8"))

            st1 = installer.install_status(home, payload_dir=ROOT, config_path=cfg_path)
            self.assertFalse(st1["needs_install"])
            self.assertFalse(st1["dual_brain_enabled"])
            self.assertEqual(st1["bg_llm"]["mode"], "local")

    def test_isolated_mode_initializes_soul_and_optional_dual_brain(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "isolated-peliane"
            cfg_path = Path(td) / "app-config.json"
            res = installer.install_apply(
                {
                    "mode": "isolated",
                    "target_home": str(home),
                    "enable_dual_brain": True,
                    "front_model": "my-chat-model",
                    "expert_provider": "openai",
                    "expert_model": "o3-mini",
                    "bg_mode": "custom",
                    "bg_api_base": "https://api.openai.com/v1",
                    "bg_model": "gpt-4o-mini",
                    "bg_api_key": "dummy-key",
                    "init_soul": True,
                },
                payload_dir=ROOT,
                config_path=cfg_path,
                persist_app_config=True,
            )
            self.assertTrue(res["ok"])
            self.assertTrue((home / "SOUL.md").is_file())
            cfg = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
            self.assertIn("deepseek-astra", cfg["plugins"]["enabled"])
            router_settings = cfg["plugins"]["entries"]["deepseek-astra"]["settings"]
            self.assertEqual(router_settings["front_model"], "my-chat-model")
            self.assertEqual(router_settings["expert_provider"], "openai")
            self.assertEqual(router_settings["expert_model"], "o3-mini")


if __name__ == "__main__":
    unittest.main()
