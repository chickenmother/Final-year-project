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

# WS6: the tiers must partition the priority list. An index slice in rerun_all.ps1
# once dropped the twelfth plan into a step that never ran, and nothing noticed; a
# partition cannot lose a plan without failing here.
try:
    import make_tiers
    tiers = json.loads((ROOT / "tools" / "plans" / "tiers.json").read_text(encoding="utf-8"))
    problems = make_tiers.partition_problems(tiers.get("tiers") or {})
    for problem in problems:
        print(f"FAIL tiers: {problem}")
    bad += len(problems)
    if not problems:
        print(f"OK   tiers.json partitions all {len(make_tiers.read_order())} grid plans")
except FileNotFoundError:
    print("FAIL tiers.json is missing; run tools/make_tiers.py")
    bad += 1
except Exception as exc:                              # noqa: BLE001 - report all
    print(f"FAIL tiers.json: {exc}")
    bad += 1

sys.exit(1 if bad else 0)

