"""Compare a clean wheel installation with the source used to build it."""

from importlib.metadata import distribution
from importlib.resources import as_file, files
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import commons_engine
from commons_engine import Engine


SOURCE = Path(__file__).resolve().parents[1]


class InstalledEngine(unittest.TestCase):
    def test_distribution(self):
        dist = distribution("software-commons-engine")
        self.assertEqual(dist.version, "1.2.1.dev2")
        self.assertEqual(commons_engine.VERSION, "1.2.1-dev.2")
        self.assertFalse(dist.requires)
        self.assertEqual(Path(commons_engine.__file__).resolve(),
                         dist.locate_file("commons_engine/__init__.py").resolve())
        self.assertNotEqual(Path(commons_engine.__file__).resolve().parent, SOURCE / "commons_engine")
        self.assertEqual(dist.metadata["License-Expression"], "Apache-2.0 AND CC-BY-4.0")
        notices = ["ATTRIBUTION.md", "DATA-LICENSE", "LICENSE", "NOTICE"]
        self.assertCountEqual(dist.metadata.get_all("License-File", []), notices)
        for name in notices:
            with self.subTest(name=name):
                path, = [p for p in dist.files if str(p).endswith(".dist-info/licenses/" + name)]
                self.assertEqual(path.locate().read_bytes(), (SOURCE / name).read_bytes())
        description = dist.read_text("METADATA").replace("\r\n", "\n")
        self.assertTrue(description.endswith((SOURCE / "README.md").read_text(encoding="utf-8")))

    def test_offline_examples(self):
        examples = files("commons_engine").joinpath("examples")
        for name, operation, inputs, expected in [
            ("observatories.json", "eligible", {"id": "w", "minimum": 300}, True),
            ("observatories.json", "eligible", {"id": "e", "minimum": 300}, None),
            ("manuscripts.json", "card", {"id": "m1", "note": True, "loose": False}, "SKETCHES\nBound"),
        ]:
            with self.subTest(name=name, inputs=inputs), as_file(examples.joinpath(name)) as path:
                self.assertEqual(path.read_bytes(), (SOURCE / "examples" / name).read_bytes())
                result = Engine.open(path).run(operation, **inputs)
                self.assertEqual(result["status"], "unresolved" if expected is None else "unqualified")
                if operation == "card":
                    self.assertEqual(result["value"]["text"], expected)
                else:
                    self.assertIs(result["value"], expected)
                with TemporaryDirectory() as folder:
                    cli = subprocess.run(
                        [sys.executable, "-I", "-B", "-m", "commons_engine", str(path.resolve()),
                         operation, "--input", "-"],
                        cwd=folder, input=json.dumps(inputs).encode(), capture_output=True,
                        check=True, timeout=30)
                self.assertEqual(json.loads(cli.stdout), result)


if __name__ == "__main__":
    unittest.main()
