import importlib.util
import stat
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "get_chrome_store_token.py"


def load_token_script():
    spec = importlib.util.spec_from_file_location("get_chrome_store_token", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ChromeStoreTokenTests(unittest.TestCase):
    def test_write_token_file_is_private_and_atomic(self):
        module = load_token_script()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "refresh-token.txt"
            target.write_text("old-token\n", encoding="utf-8")
            target.chmod(0o644)
            module.write_token_file(target, "new-token")
            self.assertEqual(target.read_text(encoding="utf-8"), "new-token\n")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(
                sorted(path.name for path in Path(tmp).iterdir()),
                ["refresh-token.txt"],
            )


if __name__ == "__main__":
    unittest.main()
