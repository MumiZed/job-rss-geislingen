from pathlib import Path
import unittest


PROJECT_DIR = Path(__file__).resolve().parents[1]
WORKFLOW = PROJECT_DIR / ".github" / "workflows" / "publish-feed.yml"


class WorkflowTests(unittest.TestCase):
    def test_stuck_pages_run_is_replaced_and_runtime_is_bounded(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")

        self.assertIn("cancel-in-progress: true", workflow)
        self.assertIn("timeout-minutes: 15", workflow)


if __name__ == "__main__":
    unittest.main()
