"""Print a complete single-file EDF source for the second experiment."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]


def calls(pairs):
    return "".join(f"    create_task(task_body, {period}, TICK_PERIOD * {cost});\n"
                   for period, cost in pairs)


def source_c():
    cases = json.loads((ROOT / "tools/cases.json").read_text(encoding="utf-8"))
    default = (ROOT / "submission/edf_sched.c").read_text(encoding="utf-8")
    original = calls(cases["A"])
    if default.count(original) != 1:
        raise ValueError("Cannot locate the four default task calls in edf_sched.c")
    return default.replace(original, calls(cases["C"]))


if __name__ == "__main__":
    sys.stdout.buffer.write(source_c().encode("utf-8"))
