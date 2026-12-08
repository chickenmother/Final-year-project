"""The two documents must keep their structure.

Twice in one afternoon a prose edit replaced a section heading along with the paragraph
it was anchored on, leaving a body of text with no heading above it. Nothing failed:
`results_sheet.py --check` only compares the generated regions, and the generated
regions were fine. These tests pin the skeleton, and the begin/end marker pairs the
generator depends on.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DOCS = ROOT / "docs"

# Prefixes, in the order they must appear. A heading may carry a suffix (a date, a
# question), so the check is on the prefix.
EXPECTED = {
    "tests_result.md": [
        "# Tests and results",
        "## Aim",
        "## Rig and protocol",
        "## How to read the numbers",
        "## 1. Combinations",
        "## 2. Load sweeps",
        "## 3. Not in the grid",
        "## 4. What the numbers say",
        "## 5. Conclusion",
        "## 6. Boundaries",
        "## 7. Where the evidence is",
    ],
    "test_history.md": [
        "# ",
        "## Current and kept datasets",
        "## Retired datasets",
        "## What the re-measurement changed",
        "## Backlog",
    ],
}


def headings(text):
    return [line.strip() for line in text.split("\n") if line.startswith("#")]


class StructureTests(unittest.TestCase):
    def test_the_sections_are_present_and_in_order(self):
        for name, expected in EXPECTED.items():
            text = (DOCS / name).read_text(encoding="utf-8")
            found = headings(text)
            position = -1
            for prefix in expected:
                index = next((i for i, line in enumerate(found)
                              if line.startswith(prefix)), None)
                self.assertIsNotNone(
                    index, f"{name}: no heading starts with {prefix!r}; found {found}")
                self.assertGreater(index, position,
                                   f"{name}: {prefix!r} is out of order")
                position = index

    def test_no_section_body_is_orphaned(self):
        # A heading lost by an edit leaves a "## ..." count that drops without any
        # other symptom, so pin a floor: these documents have many sections.
        for name in EXPECTED:
            text = (DOCS / name).read_text(encoding="utf-8")
            level_two = [line for line in headings(text) if line.startswith("## ")]
            self.assertGreaterEqual(len(level_two), 8,
                                    f"{name}: only {len(level_two)} sections left")

    def test_every_generated_marker_pair_is_balanced(self):
        for name in EXPECTED:
            text = (DOCS / name).read_text(encoding="utf-8")
            begins = re.findall(r"<!-- generated: begin ([a-z]+) -->", text)
            ends = re.findall(r"<!-- generated: end ([a-z]+) -->", text)
            self.assertEqual(sorted(begins), sorted(ends),
                             f"{name}: unbalanced generated regions")

    def test_the_documents_have_no_encoding_damage(self):
        # A patch that goes through the shell can turn arrows and dashes into "?".
        # One legitimate question mark is allowed (a heading in the Aim section).
        for name in EXPECTED:
            text = (DOCS / name).read_text(encoding="utf-8")
            bad = [i + 1 for i, line in enumerate(text.split("\n")) if "?" in line]
            self.assertLessEqual(len(bad), 1, f"{name}: stray '?' on lines {bad}")

    def test_markdown_tables_have_matching_column_counts(self):
        for name in EXPECTED:
            lines = (DOCS / name).read_text(encoding="utf-8").splitlines()
            i = 0
            while i < len(lines) - 1:
                if lines[i].startswith("|") and lines[i + 1].startswith("|---"):
                    cols = lambda row: len(row.strip().strip("|").split("|"))
                    header_n = cols(lines[i])
                    sep_n = cols(lines[i + 1])
                    self.assertEqual(
                        header_n, sep_n,
                        f"{name}:{i + 1}-{i + 2} header has {header_n} cols, "
                        f"separator has {sep_n}")
                    j = i + 2
                    while j < len(lines) and lines[j].startswith("|"):
                        row_n = cols(lines[j])
                        self.assertEqual(
                            row_n, header_n,
                            f"{name}:{j + 1} row has {row_n} cols, expected {header_n}")
                        j += 1
                    i = j
                else:
                    i += 1


if __name__ == "__main__":
    unittest.main()
