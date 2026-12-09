"""Check captured CPUlator UART against independent release, budget and policy rules."""
import argparse
import csv
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re

from prepare_edf_c import ROOT, calls, source_c

ORIGINAL_SHA = "e58f001cab00630aa7dd44b876baab5049901093c88acd9312db26aac2cc8d77"
CASES = json.loads((ROOT / "tools/cases.json").read_text(encoding="utf-8"))
PERIODIC = {"baseline": ("baseline", "RM", 40), "rm-a": ("A", "RM", 52),
            "rm-b": ("B", "RM", 40), "edf-a": ("A", "EDF", 156),
            "edf-c": ("C", "EDF", 57)}
STAMP = re.compile(r"\[(\d{4})\] (.+)")
CREATE = re.compile(r"TASK (\d+) CREATED period=(\d+) ticks, exec=(\d+) ticks")
MISS = "DEADLINE MISS-MISS-MISS-MISS-MISS-MISS-MISS"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def check_sources():
    base_path = ROOT / "baseline/rm_sched_hw.c"
    check(hashlib.sha256(base_path.read_bytes()).hexdigest() == ORIGINAL_SHA, "original SHA-256")
    base = base_path.read_text(encoding="utf-8")
    for name in ("A", "B"):
        src = (ROOT / f"rm/RM-{name}.c").read_text(encoding="utf-8")
        check(src == base.replace(calls(CASES["baseline"]), calls(CASES[name])),
              f"RM-{name}: changes outside the four task declarations")
    a = (ROOT / "submission/edf_sched.c").read_text(encoding="utf-8")
    check(a.count(calls(CASES["A"])) == 1, "RM/EDF A input mismatch")
    check(source_c().count(calls(CASES["C"])) == 1, "EDF C input")
    # Outside these four professor-marked blocks and main's input, require byte-identical text.
    def fixed(text, workload):
        for first, last in [("typedef struct {", "} tcb_t;"),
                            ("static int higher_prio(", "static void release_tasks("),
                            ("static void release_tasks(", "static int pick_task("),
                            ("int create_task(", "void start_scheduler(")]:
            left = text.index(first)
            right = text.index(last, left)
            text = text[:left] + text[right:]
        return text.replace(calls(workload), "FOUR_TASKS\n")

    check(fixed(a, CASES["A"]) == fixed(base, CASES["baseline"]), "EDF outside allowed blocks")
    for pairs in CASES.values():
        check(len(pairs) == 4 and all(0 < c < t < 160 for t, c in pairs), "case constraints")


def read_trace(path, jobs, mode=None):
    lines = path.read_text(encoding="utf-8").splitlines()
    check(lines[:2] == ["RTOS SCHEDULER", "TICK_PERIOD = 20000000 counts"], f"{path}: boot")
    created, events = [], []
    for line in lines[2:]:
        if m := CREATE.fullmatch(line):
            created.append(tuple(map(int, m.groups())))
        elif m := STAMP.fullmatch(line):
            events.append((int(m[1]), m[2]))
        else:
            check(line in {"SCHEDULER START", f"RM PRIORITY INHERITANCE {mode}"} and
                  (mode is not None or line == "SCHEDULER START"), f"unexpected UART line: {line}")
    check(lines.count("SCHEDULER START") == 1, "scheduler did not start exactly once")
    if mode:
        check(lines.count("RM PRIORITY INHERITANCE " + mode) == 1, "inheritance mode marker")
    check(created == [(i, t, c) for i, (t, c) in enumerate(jobs, 1)], "CREATED input mismatch")
    check(events and all(a[0] <= b[0] for a, b in zip(events, events[1:])), "UART tick ordering")
    return events


@dataclass
class Job:
    task: int
    release: int
    deadline: int
    remaining: int
    started: bool = False


def expected_trace(pairs, policy, end):
    active = {}
    admissions, trace = [], []
    counts = [0] * (len(pairs) + 1)
    previous = 0
    for t in range(end + 1):
        done = 0
        if previous:
            active[previous].remaining -= 1
            if active[previous].remaining == 0:
                done = previous
                del active[previous]
        for i, (period, budget) in enumerate(pairs, 1):
            if t % period:
                continue
            if i in active:
                counts[i] += 1
                trace.append((t, f"TASK {i} {MISS} {counts[i]}"))
            else:
                active[i] = Job(i, t, t + period, budget)
                admissions.append(active[i])
        if done:
            trace.append((t, f"TASK {done} END"))
        def priority(i):
            period, budget = pairs[i - 1]
            key = period if policy == "RM" else active[i].deadline
            return key, budget, i
        current = min(active, key=priority) if active else 0
        if current != previous:
            trace.append((t, f"CONTEXT SWITCH TO {current}"))
        if current and not active[current].started:
            active[current].started = True
            trace.append((t, f"TASK {current} START"))
        previous = current
    return trace, admissions


def owners(events, end):
    # Last switch at boundary t owns [t,t+1). In particular H can block at t
    # and give the processor back at t without consuming a full CPU tick.
    changes = {t: int(s.split()[-1]) for t, s in events if s.startswith("CONTEXT SWITCH TO ")}
    current = 0
    timeline = []
    for t in range(end):
        current = changes.get(t, current)
        timeline.append(current)
    return timeline


def verify_periodic(name, folder, ledger):
    case, policy, end = PERIODIC[name]
    pairs = CASES[case]
    events = read_trace(folder / name / "jtag.txt", pairs)
    check(events[-1][0] > end, f"{name}: truncated before full boundary {end}")
    actual = [(t, s) for t, s in events if t <= end]
    expected, admitted = expected_trace(pairs, policy, end)
    if actual != expected:
        k = next((k for k, (a, b) in enumerate(zip(actual, expected)) if a != b),
                 min(len(actual), len(expected)))
        raise ValueError(f"{name}: event {k}, got {actual[k:k+1]}, expected {expected[k:k+1]}")
    timeline = owners(events, end)
    due = missed = 0
    for task, (_, cost) in enumerate(pairs, 1):
        finished = [t for t, s in events if s == f"TASK {task} END"]
        for index, job in enumerate(j for j in admitted if j.task == task and j.deadline <= end):
            due += 1
            finish = finished[index] if index < len(finished) else None
            charged = timeline[job.release:job.deadline].count(task)
            met = finish is not None and finish <= job.deadline
            check(met == (charged == cost), f"{name}: T{task} deadline accounting at {job.deadline}")
            if not met:
                missed += 1
            ledger.append((name, task, job.release, job.deadline, cost, charged,
                           "" if finish is None else finish, "met" if met else "miss"))
    exp_misses = [(52, f"TASK 1 {MISS} 1")] if name == "rm-a" else []
    check([x for x in actual if "DEADLINE MISS" in x[1]] == exp_misses and
          missed == len(exp_misses), f"{name}: miss signature")
    if name == "rm-a":
        check((53, "TASK 1 END") in events, "RM A: missing late END at 53")
    util = sum(Fraction(c, t) for t, c in pairs)
    return (f"{name:9} U={float(util):.6f}   through={end:3}   last_JTAG={events[-1][0]:3}"
            f"   due={due:2}   on_time={due-missed:2}   missed={missed}   UART events checked={len(actual)}")


def verify_pi(name, folder):
    on = name == "pi-on"
    mode = "ON" if on else "OFF"
    trace = read_trace(folder / name / "jtag.txt", [(30, 6), (12, 5), (6, 2)], mode)
    grant, finish, donated = (4, 6, 6) if on else (9, 11, 30)
    mstart, mend = (6, 11) if on else (2, 7)
    common = [(0, "RELEASE 1 DEADLINE 30"), (0, "CONTEXT SWITCH TO 1"), (0, "TASK 1 START"),
              (0, "LOCK ACQUIRE 1"), (1, "RELEASE 3 DEADLINE 7"), (1, "CONTEXT SWITCH TO 3"),
              (1, "TASK 3 START"), (1, "BLOCK 3 ON OWNER 1"),
              (1, f"OWNER 1 EFFECTIVE PERIOD {donated}"), (1, "CONTEXT SWITCH TO 1"),
              (2, "RELEASE 2 DEADLINE 14")]
    medium = [(mstart, "CONTEXT SWITCH TO 2"), (mstart, "TASK 2 START")]
    if not on:
        medium.append((7, "TASK 3 DEADLINE MISS 1"))
    medium.append((mend, "TASK 2 END"))
    handoff = [(grant, f"UNLOCK 1 FROM PERIOD {donated}"), (grant, "RESTORE 1 BASE PERIOD 30"),
               (grant, "HANDOFF 1 TO 3"), (grant, "CONTEXT SWITCH TO 3"),
               (grant, "LOCK ACQUIRED AFTER WAIT 3 OWNER 3"), (finish, "UNLOCK 3 FROM PERIOD 6"),
               (finish, "RESTORE 3 BASE PERIOD 6"), (finish, "TASK 3 END")]
    switch_back = [(mend, "CONTEXT SWITCH TO 1")]
    tail = [(13, "TASK 1 END"), (13, "CONTEXT SWITCH TO 0")]
    expected = common + (handoff + medium + switch_back if on else
                         medium + switch_back + handoff + [(finish, "CONTEXT SWITCH TO 1")]) + tail
    check(trace == expected, f"{name}: releases, locks, handoff, restore, dispatch or completion differ")
    actual_cpu = owners(trace, 13)
    expected_cpu = ([1]*4 + [3]*2 + [2]*5 + [1]*2 if on else
                    [1]*2 + [2]*5 + [1]*2 + [3]*2 + [1]*2)
    check(actual_cpu == expected_cpu, f"{name}: full CPU timeline")
    block = next(t for t, s in trace if s.startswith("BLOCK 3 "))
    acquired = next(t for t, s in trace if s == "LOCK ACQUIRED AFTER WAIT 3 OWNER 3")
    ended = next(t for t, s in trace if s == "TASK 3 END")
    return (f"{name:9} H block={block} grant={acquired} wait={acquired-block} END={ended} D=7"
            f" miss={int(ended>7)}   M=[{mstart},{mend})   L effective={donated}->30 at {grant}"
            f"   L END=13"), (acquired-block, ended)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=ROOT / "evidence")
    parser.add_argument("--report-dir", type=Path, help="also write verification.txt and deadline_jobs.tsv")
    args = parser.parse_args()
    check_sources()
    ledger = []
    report = ["PASS original SHA-256; RM only four task calls; EDF scope and identical A input"]
    report.extend(verify_periodic(case, args.evidence, ledger) for case in PERIODIC)
    off, off_stats = verify_pi("pi-off", args.evidence)
    on, on_stats = verify_pi("pi-on", args.evidence)
    check(off_stats[0] - on_stats[0] == 5 and off_stats[1] - on_stats[1] == 5,
          "inheritance comparison")
    report += [off, on, "PASS all seven CPUlator traces"]
    summary = "\n".join(report) + "\n"
    print(summary, end="")
    if args.report_dir:
        args.report_dir.mkdir(parents=True, exist_ok=True)
        (args.report_dir / "verification.txt").write_text(summary, encoding="utf-8")
        with (args.report_dir / "deadline_jobs.tsv").open("w", encoding="utf-8", newline="") as out:
            w = csv.writer(out, delimiter="\t", lineterminator="\n")
            w.writerow(["case", "task", "release", "deadline", "required_cpu_ticks",
                        "observed_cpu_ticks_by_deadline", "observed_END", "result"])
            w.writerows(ledger)


if __name__ == "__main__":
    main()
