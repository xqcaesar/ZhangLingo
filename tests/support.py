import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class IsolatedCase(unittest.TestCase):
    """All mutable paths point inside one test-owned directory."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory(prefix="zhanglingo-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        self.data.mkdir()

    def isolate(self, module, *, allow=()):
        original = Path(module.__file__).resolve().parent
        for key, value in list(vars(module).items()):
            if key in allow or not isinstance(value, Path) or not value.is_relative_to(original):
                continue
            if key.isupper():
                self.enterContext(patch.object(module, key, self.root / value.relative_to(original)))
