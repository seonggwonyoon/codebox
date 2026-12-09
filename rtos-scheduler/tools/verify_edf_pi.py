"""Check the EDF priority-inheritance traces (evidence/edf-pi-off|on/jtag.txt); Python 3.9+.

From CONTEXT SWITCH lines alone, rebuild who owned each tick, replay every job of
every task, and compare the computed finish tick with the logged TASK n END and
with the job's deadline. Then assert the inversion story for each mode.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = {1: (30, 10), 2: (12, 5), 3: (10, 2)}  # id: (period, exec)  L, M, H
END = 60  # hyperperiod lcm(30, 12, 10)


def jobs(log):
    events = [(int(m[1]), m[2]) for m in re.finditer(r"^\[(\d{4})\] (.*)$", log, re.M)]
    owner, cur = {}, 0
    switches = {t: int(e.split()[-1]) for t, e in events if e.startswith("CONTEXT SWITCH TO")}
    last = max(t for t, _ in events)
    for t in range(last):
        cur = switches.get(t, cur)
        owner[t] = cur
    ends = {i: [t for t, e in events if e == f"TASK {i} END"] for i in TASKS}
    out = []
    for i, (T, C) in TASKS.items():
        release, t = 0, 0
        for n in range(len(ends[i])):
            t, used = max(t, release), 0
            while used < C:
                used += owner.get(t) == i and t >= release
                t += 1
            assert t == ends[i][n], f"T{i} job {n}: computed finish {t}, JTAG END {ends[i][n]}"
            out.append((i, release, release + T, t))
            release = -(-t // T) * T  # kernel drops releases missed while late
    return events, out


def check(mode):
    log = (ROOT / f"evidence/edf-pi-{mode}/jtag.txt").read_text(encoding="utf-8")
    assert f"INHERITANCE {mode.upper()}" in log
    events, js = jobs(log)
    due = [j for j in js if j[2] <= END]
    missed = [j for j in due if j[3] > j[2]]
    logged = [(t, e) for t, e in events if "DEADLINE MISS" in e and t <= END]
    assert len(missed) == len(logged), (missed, logged)
    ev = set(events)
    if mode == "off":
        assert missed == [(3, 10, 20, 22)], missed           # H misses deadline 20
        assert (10, "OWNER 1 EFFECTIVE DEADLINE 30") in ev   # no inheritance
        assert (12, "CONTEXT SWITCH TO 2") in ev             # M preempts lock owner L
        assert (20, "HANDOFF TO 3") in ev
    else:
        assert not missed, missed
        assert (10, "OWNER 1 EFFECTIVE DEADLINE 20") in ev   # L inherits H's deadline
        assert not any(t == 12 and e == "CONTEXT SWITCH TO 2" for t, e in events)
        assert (15, "HANDOFF TO 3") in ev
    h = next(j for j in js if j[0] == 3 and j[1] == 10)
    print(f"edf-pi-{mode:3}  jobs due<= {END}: {len(due):2}  missed={len(missed)}  "
          f"H job@10: deadline {h[2]}, END {h[3]}")


if __name__ == "__main__":
    for mode in ("off", "on"):
        check(mode)
    print("PASS EDF priority inheritance traces")
    sys.exit(0)
