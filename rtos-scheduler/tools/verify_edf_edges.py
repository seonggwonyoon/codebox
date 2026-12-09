"""Exercise actual comparator and release function on the host, isolated from MMIO and trap assembly."""
import os
from pathlib import Path
import subprocess
import tempfile

from prepare_edf_c import ROOT

source = (ROOT / "submission/edf_sched.c").read_text(encoding="utf-8")


def through(start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


defs = through("enum { T_NONE", "tcb_t tcb[")
functions = through("static int higher_prio(", "static int pick_task(")
driver = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>
DEFINITIONS
static tcb_t tcb[5];
static unsigned int tick_count;
static int num_task = 4, log_calls;
static void log_line(const char *prefix, int id, const char *event, int count)
{
    assert(strcmp(prefix, "TASK ") == 0);
    assert(strstr(event, "DEADLINE MISS") && id == 3 && count == 1);
    ++log_calls;
}
FUNCTIONS
int main(void)
{
    tcb[1].deadline = 9; tcb[2].deadline = 10;
    assert(higher_prio(1,2) && !higher_prio(2,1));
    tcb[1].deadline = 0xfffffffeu; tcb[2].deadline = 2;
    assert(higher_prio(1,2) && !higher_prio(2,1));
    tcb[1].deadline = tcb[2].deadline = 15;
    tcb[1].exec = 3; tcb[2].exec = 2;
    assert(higher_prio(2,1) && !higher_prio(1,2));
    tcb[1].exec = 2;
    assert(higher_prio(1,2) && !higher_prio(2,1));

    for (int i = 1; i <= 4; ++i) {
        tcb[i].deadline = 10;
        tcb[i].period = 10;
        tcb[i].exec_ticks = 3;
    }
    tcb[1].state = T_WAITING;
    tcb[2].state = T_RUNNING; tcb[2].remain = 0;
    tcb[3].state = T_READY; tcb[3].remain = 1;
    tcb[4].state = T_NONE;
    tick_count = 9;
    release_tasks();
    assert(tcb[1].state == T_WAITING && !tcb[2].pending && log_calls == 0);
    tick_count = 10;
    release_tasks();
    assert(tcb[1].state == T_READY && tcb[1].remain == 3 && tcb[1].deadline == 20);
    assert(tcb[2].state == T_RUNNING && tcb[2].pending && tcb[2].remain == 0);
    assert(tcb[2].deadline == 20 && !tcb[2].miss);
    assert(tcb[3].deadline == 10 && tcb[3].remain == 1 && !tcb[3].pending);
    assert(tcb[3].miss == 1 && log_calls == 1 && tcb[4].state == T_NONE);
    puts("PASS host EDF actual-C edges: deadline order, wrap comparison, ties, release, pending, miss, inactive");
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    cfile, binary = Path(tmp) / "edges.c", Path(tmp) / "edges"
    cfile.write_text(driver.replace("DEFINITIONS", defs).replace("FUNCTIONS", functions),
                     encoding="utf-8")
    subprocess.run([os.getenv("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(cfile), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
