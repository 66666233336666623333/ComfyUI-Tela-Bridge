from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prompt_output import PromptOutput


class TestPromptOutput(TestCase):
    def test_targeted_offload(self):
        mm = Mock()
        patcher = object()
        clip = SimpleNamespace(patcher=patcher)
        result = PromptOutput.finish(clip, "本段原文", mm)
        mm.unload_model_and_clones.assert_called_once_with(patcher)
        mm.unload_all_models.assert_not_called()
        self.assertEqual(result["ui"]["text"], ["本段原文"])
        self.assertEqual(result["result"], ("本段原文",))

    def test_no_global_fallback(self):
        mm = SimpleNamespace(unload_all_models=Mock())
        with self.assertLogs(level="WARNING"):
            self.assertEqual(PromptOutput.finish(SimpleNamespace(patcher=object()), "草稿", mm)["result"], ("草稿",))
        mm.unload_all_models.assert_not_called()
