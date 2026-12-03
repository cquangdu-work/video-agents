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

    def test_detects_platform_tokens_db_files_and_filled_example(self):
        # mẫu ghép từ mảnh để chính file test này không bị quét ra
        meta = "EAA" + "B" * 45
        ya29 = "ya29." + "a" * 35
        refresh = "1//0" + "g" * 35
        hits = self.mod.scan_text("a.py", f"m='{meta}'\ny='{ya29}'\nr='{refresh}'\nssh ubuntu@" + "203.0.113.7\n")
        self.assertEqual(len(hits), 4)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            for rel in ("data/pipeline.db", "data/learned.yaml", "vm.pem"):
                (root / rel).write_text("x", encoding="utf-8")
            (root / ".env.example").write_text("GEMINI_API_KEY=\nYT_CLIENT_SECRET=thatsecret\nX_TOKEN=<điền>\n",
                                               encoding="utf-8")
            bad = self.mod.scan_repo(root, ["data/pipeline.db", "data/learned.yaml", "vm.pem", ".env.example"])
        self.assertEqual(len(bad), 4)
        self.assertTrue(any("YT_CLIENT_SECRET" in b for b in bad))

    def test_real_repository_has_zero_leaked_secrets(self):
        self.assertEqual(self.mod.scan_repo(ROOT), [])


if __name__ == "__main__":
    unittest.main()
