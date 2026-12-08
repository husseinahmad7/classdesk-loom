import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "stage_desks", Path(__file__).resolve().parents[1] / "scripts/stage-desks.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StageDesksTests(unittest.TestCase):
    def setUp(self):
        scope = tempfile.TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.root = Path(scope.name)
        self.output = self.root / "private-staged"

    def make_desk(self, slug):
        app = self.root / "apps" / slug
        desk = app / "desk"
        desk.mkdir(parents=True)
        (app / "loom_app.toml").write_text("fictional generated metadata")
        for filename in module.PUBLIC_ASSETS:
            (desk / filename).write_text(f"{slug}/{filename}")
        (desk / "nonpublic.json").write_text("Not a frontend asset")
        return desk

    def test_isolated_static_names_and_no_extra_files(self):
        self.make_desk("booking")
        self.make_desk("support")
        module.build(self.root, self.output, ["booking", "support"])
        for slug in ("booking", "support"):
            desk = self.output / "desks" / slug
            self.assertEqual({p.name for p in desk.iterdir()}, set(module.PUBLIC_ASSETS))
            self.assertEqual((desk / "app.js").read_text(), f"{slug}/app.js")
            self.assertIn(f"/desks/{slug}/index.html", (self.output / "index.html").read_text())

    def test_reject_unsafe_selection_and_existing_output(self):
        self.make_desk("support")
        for slugs in ([], ["support", "support"], ["../support"], ["SUPPORT"], ["missing"]):
            with self.subTest(slugs=slugs), self.assertRaises(ValueError):
                module.build(self.root, self.output, slugs)
            self.assertFalse(self.output.exists())
        self.output.mkdir()
        (self.output / "marker").write_text("untouched")
        with self.assertRaises(ValueError):
            module.build(self.root, self.output, ["support"])
        self.assertEqual((self.output / "marker").read_text(), "untouched")

    def test_symlink_or_incomplete_second_app_refuses_whole_stage(self):
        self.make_desk("support")
        desk = self.make_desk("booking")
        (desk / "config.json").unlink()
        with self.assertRaises(ValueError):
            module.build(self.root, self.output, ["support", "booking"])
        (desk / "config.json").symlink_to(self.root / "apps/support/desk/config.json")
        with self.assertRaises(ValueError):
            module.build(self.root, self.output, ["support", "booking"])
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
