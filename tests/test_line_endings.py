r"""Every file the pipeline writes must be byte-identical on every OS.

On Windows, Path.write_text translates "\n" to "\r\n" unless told not to.
The published manifests hash those bytes, and Vercel builds from a Linux
checkout, so a CRLF file hashed on Windows failed verification on every
deploy. Each write must pin newline="\n".
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted(
    [*ROOT.glob("run_*.py"), ROOT / "sync_data.py", ROOT / "fetch_market_data.py",
     *(ROOT / "src").glob("*.py"), *(ROOT / "tools").glob("*.py")]
)


def _write_text_calls(source: str) -> list[str]:
    calls = []
    for match in re.finditer(r"\.write_text\(", source):
        depth, k = 1, match.end()
        while depth and k < len(source):
            depth += {"(": 1, ")": -1}.get(source[k], 0)
            k += 1
        calls.append(source[match.start():k])
    return calls


class LineEndingTests(unittest.TestCase):

    def test_every_write_text_pins_lf(self):
        offenders = [
            f"{path.relative_to(ROOT)}: {call[:60]}"
            for path in SOURCES
            for call in _write_text_calls(path.read_text(encoding="utf-8"))
            if r'newline="\n"' not in call
        ]
        self.assertEqual(offenders, [])

    def test_git_does_not_rewrite_the_generated_trees(self):
        attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("data/** -text", attributes)
        self.assertIn("frontend/public/data/** -text", attributes)


if __name__ == "__main__":
    unittest.main()
