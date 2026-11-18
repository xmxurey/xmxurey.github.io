import unittest

from tests import support


class Importable(unittest.TestCase):
    def test_support_imports_via_package(self):
        self.assertTrue((support.ROOT / "tools" / "versions.env").is_file())


if __name__ == "__main__":
    unittest.main()
