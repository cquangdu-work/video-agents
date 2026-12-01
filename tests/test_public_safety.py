"""Test chốt bảo mật repo công khai (`tools/check_public_safety.py`, luật AGENTS.md)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_checker():
    spec = importlib.util.spec_from_file_location("check_public_safety", ROOT / "tools" / "check_public_safety.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PublicSafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_checker()

    def test_detects_synthetic_keys_tokens_and_secret_paths(self):
        fake_google = "AIza" + "SyA1234567890abcdefghijklmnopqrstuv"
        fake_tg = "1234567890:" + "AAH1234567890abcdefghijklmnopqrstuv"
        fake_oauth = "GOCSPX-" + "1234567890abcdefghijklmno"
        hits = self.mod.scan_text("a.py", f"k='{fake_google}'\nt='{fake_tg}'\no='{fake_oauth}'\n")
        self.assertEqual(len(hits), 3)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".env").write_text("X=1\n", encoding="utf-8")
            (root / ".env.example").write_text("X=\n", encoding="utf-8")
            bad = self.mod.scan_repo(root, [".env", ".env.example"])
            self.assertEqual(len(bad), 1)
            self.assertIn(".env:", bad[0])

    def test_real_repository_has_zero_leaked_secrets(self):
        self.assertEqual(self.mod.scan_repo(ROOT), [])


if __name__ == "__main__":
    unittest.main()
