"""Load every bundled test plan (regression gate for plan-schema changes).

Both folders are validated: ``tools/plans/`` holds the canonical matrix and
``tools/plans/archive/`` the historical plans that archived reports still refer
to (they must remain loadable even though they are not run any more).
"""
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.testplan import TestPlan

bad = 0
count = 0
for folder in ("plans", "plans/archive"):
    for path in sorted(glob.glob(str(ROOT / "tools" / folder / "*.json"))):
        count += 1
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
        try:
            plan = TestPlan.from_dict(raw)
            plan.validate()
            table = plan.placement_table()
            tag = " [archive]" if "archive" in folder else ""
            print(f"OK   {path}  placement={plan.placement}"
                  f"{' ' + str(table) if table else ''}{tag}")
        except Exception as exc:                      # noqa: BLE001 - report all
            bad += 1
            print(f"FAIL {path}: {exc}")
print(f"\n{count} plans checked, {bad} failed")
sys.exit(1 if bad else 0)

