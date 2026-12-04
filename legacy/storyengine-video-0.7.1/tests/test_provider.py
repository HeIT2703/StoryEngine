import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from storyengine_video.provider import classify_failure


class ProviderTests(unittest.TestCase):
    def test_local_provider_down_reports_recovery_without_schema_retry(self):
        code, message = classify_failure("Connection failed: error sending request")
        self.assertEqual(code, "PROVIDER_UNREACHABLE")
        self.assertIn("ProxyPal", message)


if __name__ == "__main__":
    unittest.main()
