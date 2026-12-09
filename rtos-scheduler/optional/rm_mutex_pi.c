/* 선택 실험 | 고정 RM 우선순위, 단일 mutex, 한 역할당 첫 작업 하나.
 * 한 번에 한 모드만 실행한다. ON=1, OFF=0. JTAG의 PERIOD는 작을수록 높다.
 */
#ifndef ENABLE_INHERITANCE
#define ENABLE_INHERITANCE 1
#endif

/* 시스템 소프트웨어 과제: 소형 선점형 RTOS 스케줄러 (RISC-V, DE10-Lite)
 *
 * 실행 방법
 *   1. https://cpulator.01xz.net/?sys=rv32-de10-lite 를 연다.
 *   2. Editor 창의 Language 를 C 로 바꾸고, 이 파일 전체를 붙여 넣는다.
 *   3. Settings 의 Debugging Checks 에서 다음 다섯 항목의 체크를 끈다. (끄지 않으면 실행 직후 멈춘다)
 *        - Interrupt clobbered sp, ra, or bad return
 *        - Interrupt clobbered a register
 *        - Interrupt handler executed too long
 *        - Interrupt nesting too deep
 *        - Memory access to unallocated stack space
 *   4. Compile and Load (F5) 를 누른 뒤 Continue (F3) 로 실행한다.
 *
 * 실행하면 보이는 것
 *   - VGA pixel buffer : 태스크별 실행 그래프. 가로 한 칸이 1 틱이고, 위에서부터 태스크 1, 2, 3, 4 이다.
 *   - JTAG UART        : 실행 기록. 줄 앞의 [nnnn] 은 틱 번호이다.
 *   - Seven-segment    : HEX0 ~ HEX3
 *
 * "내부를 이해할 필요 없음" 이라고 표시한 두 부분(화면 출력, JTAG UART 출력)의 함수들은
 * 무엇을 하는 함수인지만 알고 쓰면 된다. 그 밖의 코드는 모두 이해해야 한다.
 */

#define TIMER_BASE      0xFF202000
#define MSWI_BASE       0xFF202110
#define HEX3_0_BASE     0xFF200020
#define JTAG_UART_BASE  0xFF201000
#define PIXEL_BUF_BASE  0x08000000
#define IRQ_TIMER       16
#define IRQ_MSWI        3
#define MCAUSE_INT      0x80000000u

#define TICK_PERIOD     20000000
#define MAX_TASK        4
#define STACK_SIZE      2048
#define FRAME_WORDS     32

#define SCREEN_W        160
#define SCREEN_H        120
#define X_MAX           (SCREEN_W - 1)
#define TASK_PITCH      15
#define RUN_RAISE       10
#define WHITE           0xFFFF

enum { T_NONE = 0, T_READY, T_RUNNING, T_WAITING, T_BLOCKED };

typedef struct {
    unsigned int period;
    unsigned int exec;
    unsigned int exec_ticks;
    volatile unsigned int remain;  /* 타이머 IRQ가 소비한 실제 CPU 틱 */
    int state;
    unsigned int release_at;
    unsigned int effective_period;
    unsigned int sp;
    unsigned int miss;
} tcb_t;

tcb_t tcb[MAX_TASK + 1];
static unsigned char stacks[MAX_TASK][STACK_SIZE] __attribute__((aligned(16)));

int                   num_task = 0;
volatile int          current_task = 0;
volatile unsigned int tick_count = 0;
int                   scheduler_started = 0;

volatile int *timer_ptr = (int *)TIMER_BASE;
volatile int *mswi_ptr  = (int *)MSWI_BASE;
volatile int *uart_ptr  = (int *)JTAG_UART_BASE;

extern void trap_entry(void);
unsigned int trap_handler(unsigned int sp);
void task_exit(void);

asm(
    ".section .text\n"
    ".align 2\n"
    ".globl trap_entry\n"
    "trap_entry:\n"
    "    addi  sp, sp, -128\n"
    "    sw    ra,    4(sp)\n"
    "    sw    t0,   20(sp)\n"
    "    sw    t1,   24(sp)\n"
    "    sw    t2,   28(sp)\n"
    "    sw    s0,   32(sp)\n"
    "    sw    s1,   36(sp)\n"
    "    sw    a0,   40(sp)\n"
    "    sw    a1,   44(sp)\n"
    "    sw    a2,   48(sp)\n"
    "    sw    a3,   52(sp)\n"
    "    sw    a4,   56(sp)\n"
    "    sw    a5,   60(sp)\n"
    "    sw    a6,   64(sp)\n"
    "    sw    a7,   68(sp)\n"
    "    sw    s2,   72(sp)\n"
    "    sw    s3,   76(sp)\n"
    "    sw    s4,   80(sp)\n"
    "    sw    s5,   84(sp)\n"
    "    sw    s6,   88(sp)\n"
    "    sw    s7,   92(sp)\n"
    "    sw    s8,   96(sp)\n"
    "    sw    s9,  100(sp)\n"
    "    sw    s10, 104(sp)\n"
    "    sw    s11, 108(sp)\n"
    "    sw    t3,  112(sp)\n"
    "    sw    t4,  116(sp)\n"
    "    sw    t5,  120(sp)\n"
    "    sw    t6,  124(sp)\n"
    "    csrr  t0, mepc\n"
    "    sw    t0,    0(sp)\n"
    "    mv    a0, sp\n"
    "    call  trap_handler\n"
    "    mv    sp, a0\n"
    "    lw    t0,    0(sp)\n"
    "    csrw  mepc, t0\n"
    "    lw    ra,    4(sp)\n"
    "    lw    t0,   20(sp)\n"
    "    lw    t1,   24(sp)\n"
    "    lw    t2,   28(sp)\n"
    "    lw    s0,   32(sp)\n"
    "    lw    s1,   36(sp)\n"
    "    lw    a0,   40(sp)\n"
    "    lw    a1,   44(sp)\n"
    "    lw    a2,   48(sp)\n"
    "    lw    a3,   52(sp)\n"
    "    lw    a4,   56(sp)\n"
    "    lw    a5,   60(sp)\n"
    "    lw    a6,   64(sp)\n"
    "    lw    a7,   68(sp)\n"
    "    lw    s2,   72(sp)\n"
    "    lw    s3,   76(sp)\n"
    "    lw    s4,   80(sp)\n"
    "    lw    s5,   84(sp)\n"
    "    lw    s6,   88(sp)\n"
    "    lw    s7,   92(sp)\n"
    "    lw    s8,   96(sp)\n"
    "    lw    s9,  100(sp)\n"
    "    lw    s10, 104(sp)\n"
    "    lw    s11, 108(sp)\n"
    "    lw    t3,  112(sp)\n"
    "    lw    t4,  116(sp)\n"
    "    lw    t5,  120(sp)\n"
    "    lw    t6,  124(sp)\n"
    "    addi  sp, sp, 128\n"
    "    mret\n"
);

/* ===== 화면 출력 (VGA pixel buffer) : 내부를 이해할 필요 없음 ===== */
static inline volatile short *pixel_addr(int x, int y)
{
    return (volatile short *)(PIXEL_BUF_BASE + (y << 9) + (x << 1));
}

void plot_pixel(int x, int y, short color)
{
    *pixel_addr(x, y) = color;
}

void draw_vline(int x, int y1, int y2, short color)
{
    for (int y = y1; y <= y2; y++)
        plot_pixel(x, y, color);
}

void clear_screen(void)
{
    for (int y = 0; y < SCREEN_H; y++) {
        volatile int *p = (volatile int *)pixel_addr(0, y);
        for (int i = 0; i < SCREEN_W / 2; i++)
            p[i] = 0;
    }
}

void scroll_left(int y_top, int y_bottom)
{
    for (int y = y_top; y <= y_bottom; y++) {
        volatile unsigned int *p = (volatile unsigned int *)pixel_addr(0, y);
        unsigned int cur = p[0];
        for (int i = 0; i < SCREEN_W / 2 - 1; i++) {
            unsigned int next = p[i + 1];
            p[i] = (cur >> 16) | (next << 16);
            cur = next;
        }
        p[SCREEN_W / 2 - 1] = cur >> 16;
    }
}

static void draw_column(int col, int prev, int cur)
{
    int x = (col <= X_MAX) ? col : X_MAX;

    for (int id = 1; id <= num_task; id++) {
        int base = id * TASK_PITCH;
        if (id != cur)        plot_pixel(x, base, WHITE);
        else if (prev != cur) draw_vline(x, base - RUN_RAISE, base, WHITE);
        else                  plot_pixel(x, base - RUN_RAISE, WHITE);
    }
    if (prev > 0 && prev != cur && x > 0)
        draw_vline(x - 1, prev * TASK_PITCH - RUN_RAISE, prev * TASK_PITCH, WHITE);
}

/* ===== JTAG UART 출력 : 내부를 이해할 필요 없음 ===== */
void put_jtag(char c)
{
    while ((uart_ptr[1] & 0xFFFF0000) == 0) ;
    uart_ptr[0] = c;
}

void put_str(const char *s) { while (*s) put_jtag(*s++); }

void put_dec(unsigned int v)
{
    char buf[10];
    int n = 0;
    do { buf[n++] = '0' + v % 10; v /= 10; } while (v);
    while (n) put_jtag(buf[--n]);
}

void log_line(const char *pre, int n, const char *post, int m)
{
    unsigned int mie;
    asm volatile("csrrci %0, mstatus, 0x8" : "=r"(mie) : : "memory");
    unsigned int t = tick_count;
    put_jtag('[');
    for (unsigned int d = 1000; d; d /= 10) put_jtag('0' + (t / d) % 10);
    put_str("] ");
    put_str(pre);
    if (n >= 0) put_dec((unsigned int)n);
    put_str(post);
    if (m >= 0) { put_jtag(' '); put_dec((unsigned int)m); }
    put_jtag('\n');
    if (mie & 0x8) asm volatile("csrsi mstatus, 0x8" : : : "memory");
}

/* ===== 여기부터는 모두 이해해야 한다 ===== */
static int higher_prio(int a, int b)
{
    if (tcb[a].effective_period != tcb[b].effective_period)
        return tcb[a].effective_period < tcb[b].effective_period;
    if (tcb[a].exec   != tcb[b].exec)   return tcb[a].exec   < tcb[b].exec;
    return a < b;
}

/* 이 실험은 세 역할의 첫 작업만 release한다. */
static void release_tasks(void)
{
    for (int id = 1; id <= num_task; ++id) {
        tcb_t *t = &tcb[id];
        if (t->state == T_WAITING && tick_count == t->release_at) {
            t->state = T_READY;
            log_line("RELEASE ", id, " DEADLINE", (int)(t->release_at + t->period));
        }
        if (t->state != T_NONE && t->remain && tick_count == t->release_at + t->period) {
            ++t->miss;
            log_line("TASK ", id, " DEADLINE MISS", (int)t->miss);
        }
    }
}

static int pick_task(void)
{
    int best = 0;
    for (int id = 1; id <= num_task; id++) {
        if (tcb[id].state != T_READY && tcb[id].state != T_RUNNING) continue;
        if (best == 0 || higher_prio(id, best)) best = id;
    }
    return best;
}

static int tick(void)
{
    static int prev_owner = -1;
    int cur = current_task;
    int finishing = 0;

    *timer_ptr = 0;
    tick_count++;

    if (cur != 0 && tcb[cur].remain > 0 && --tcb[cur].remain == 0)
        finishing = 1;
    release_tasks();

    int col = (int)tick_count - 1;
    if (col > X_MAX)
        scroll_left(0, num_task * TASK_PITCH);
    draw_column(col, prev_owner, cur);
    prev_owner = cur;

    return finishing;
}

unsigned int trap_handler(unsigned int sp)
{
    unsigned int mcause;
    asm volatile("csrr %0, mcause" : "=r"(mcause));

    if (mcause == (MCAUSE_INT | IRQ_TIMER)) {
        if (tick()) return sp;
    } else if (mcause == (MCAUSE_INT | IRQ_MSWI)) {
        *mswi_ptr = 0;
    } else {
        put_str("TRAP !!!");
        for (;;) ;
    }

    int prev = current_task;
    int next = pick_task();
    tcb[prev].sp = sp;
    if (next != prev) {
        log_line("CONTEXT SWITCH TO ", next, "", -1);
        if (tcb[prev].state == T_RUNNING) tcb[prev].state = T_READY;
        tcb[next].state = T_RUNNING;
        current_task = next;
    }
    return tcb[next].sp;
}

static void yield(void)
{
    *mswi_ptr = 1;
    while (*mswi_ptr & 1) ;
}

/* L과 H만 잠그므로 대기자는 최대 한 명이다. 잠금 중첩은 사용하지 않는다. */
static struct {
    int owner;
    int waiter;
} lock;

static unsigned int irq_save(void)
{
    unsigned int old;
    asm volatile("csrrci %0, mstatus, 8" : "=r"(old) : : "memory");
    return old;
}

static void irq_restore(unsigned int old)
{
    if (old & 8u) asm volatile("csrsi mstatus, 8" : : : "memory");
}

static void mutex_lock(int id)
{
    unsigned int old = irq_save();
    if (!lock.owner) {
        lock.owner = id;
        log_line("LOCK ACQUIRE ", id, "", -1);
        irq_restore(old);
        return;
    }
    int owner = lock.owner;
    lock.waiter = id;
    tcb[id].state = T_BLOCKED;
    log_line("BLOCK ", id, " ON OWNER", owner);
    if (ENABLE_INHERITANCE && tcb[id].effective_period < tcb[owner].effective_period)
        tcb[owner].effective_period = tcb[id].effective_period;
    log_line("OWNER ", owner, " EFFECTIVE PERIOD", (int)tcb[owner].effective_period);
    irq_restore(old);
    yield();  /* 원래 스택으로 돌아오면 unlock이 이미 소유권을 넘긴 상태 */
}

static void mutex_unlock(int id)
{
    unsigned int old = irq_save();
    log_line("UNLOCK ", id, " FROM PERIOD", (int)tcb[id].effective_period);
    tcb[id].effective_period = tcb[id].period;
    log_line("RESTORE ", id, " BASE PERIOD", (int)tcb[id].effective_period);
    int next = lock.waiter;
    lock.owner = next;
    lock.waiter = 0;
    if (next) {
        tcb[next].state = T_READY;
        log_line("HANDOFF ", id, " TO", next);
    }
    irq_restore(old);
    if (next) yield();
}

void task_exit(void)
{
    asm volatile("csrci mstatus, 0x8" ::: "memory");
    tcb[current_task].state = T_NONE;
    asm volatile("csrsi mstatus, 0x8" ::: "memory");
    yield();
    for (;;) ;
}

void hex_step(int id)
{
    static unsigned int  hex_shadow;
    static unsigned char pos[MAX_TASK + 1];
    if (id < 1 || id > 4) return;

    int shift = (id - 1) * 8;
    unsigned int mie;
    asm volatile("csrrci %0, mstatus, 0x8" : "=r"(mie) : : "memory");
    hex_shadow = (hex_shadow & ~(0xFFu << shift)) | ((1u << pos[id]) << shift);
    *(volatile unsigned int *)HEX3_0_BASE = hex_shadow;
    if (mie & 0x8) asm volatile("csrsi mstatus, 0x8" : : : "memory");
    pos[id] = (pos[id] + 1) % 6;
}

enum { LOW = 1, MEDIUM = 2, HIGH = 3 };
enum { LOW_CRITICAL_TICKS = 4 };

void task_body(int id, unsigned int exec_ticks)
{
    log_line("TASK ", id, " START", -1);
    hex_step(id);
    if (id == LOW) {
        mutex_lock(id);
        while (tcb[id].remain > exec_ticks - LOW_CRITICAL_TICKS) { }
        mutex_unlock(id);
    } else if (id == HIGH) {
        mutex_lock(id);
        log_line("LOCK ACQUIRED AFTER WAIT ", id, " OWNER", lock.owner);
    }

    while (tcb[id].remain) { }
    if (id == HIGH) mutex_unlock(id);
    log_line("TASK ", id, " END", -1);
    /* create_task의 초기 ra는 task_exit이다. */
}

int create_task(void (*func)(int, unsigned int), unsigned int period_ticks, unsigned int exec_cycles)
{
    if (func == 0 || period_ticks == 0 || exec_cycles == 0) return 0;
    if (num_task >= MAX_TASK || scheduler_started) return 0;

    int id = ++num_task;
    tcb_t *t = &tcb[id];
    t->period = period_ticks;
    t->exec   = exec_cycles;
    t->exec_ticks = (exec_cycles + TICK_PERIOD - 1) / TICK_PERIOD;
    t->remain = t->exec_ticks;
    t->release_at = 0;
    t->effective_period = period_ticks;
    t->state  = T_READY;
    t->miss   = 0;

    unsigned int *frame = (unsigned int *)&stacks[id - 1][STACK_SIZE] - FRAME_WORDS;
    for (int i = 0; i < FRAME_WORDS; i++) frame[i] = 0;
    frame[0]  = (unsigned int)func;
    frame[1]  = (unsigned int)task_exit;
    frame[10] = (unsigned int)id;
    frame[11] = t->exec_ticks;
    t->sp = (unsigned int)frame;

    put_str("TASK ");        put_dec((unsigned int)id);
    put_str(" CREATED period="); put_dec(period_ticks);
    put_str(" ticks, exec=");    put_dec(t->exec_ticks);
    put_str(" ticks\n");
    return id;
}

void start_scheduler(void)
{
    scheduler_started = 1;
    tcb[0].state = T_RUNNING;
    current_task = 0;
    tick_count = 0;

    asm volatile("csrw mtvec, %0" :: "r"(trap_entry));

    *mswi_ptr = 0;
    *(timer_ptr + 1) = 0x8;
    *timer_ptr = 0;
    *(timer_ptr + 2) = (TICK_PERIOD - 1) & 0xFFFF;
    *(timer_ptr + 3) = ((TICK_PERIOD - 1) >> 16) & 0xFFFF;
    *(timer_ptr + 1) = 0x7;

    asm volatile("csrs mie, %0" :: "r"((1 << IRQ_TIMER) | (1 << IRQ_MSWI)));
    asm volatile("csrsi mstatus, 0x8");

    yield();
}

int main(void)
{
    clear_screen();

    put_str("RTOS SCHEDULER\n");
    put_str("TICK_PERIOD = ");      put_dec(TICK_PERIOD);       put_str(" counts\n");

    put_str(ENABLE_INHERITANCE ? "RM PRIORITY INHERITANCE ON\n" : "RM PRIORITY INHERITANCE OFF\n");
    /* id, nominal period, CPU budget, release: L=(1,30,6,0), M=(2,12,5,2), H=(3,6,2,1). */
    create_task(task_body, 30, TICK_PERIOD * 6);
    create_task(task_body, 12, TICK_PERIOD * 5);
    create_task(task_body,  6, TICK_PERIOD * 2);
    tcb[MEDIUM].release_at = 2;
    tcb[MEDIUM].state = T_WAITING;
    tcb[HIGH].release_at = 1;
    tcb[HIGH].state = T_WAITING;
    log_line("RELEASE ", LOW, " DEADLINE", 30);

    put_str("SCHEDULER START\n");
    start_scheduler();

    for (;;)
        ;
}