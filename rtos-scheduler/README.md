# 소형 선점형 RTOS 스케줄러: Rate Monotonic에서 EDF까지

CPUlator RISC-V DE10-Lite에서 도는 선점형 스케줄러 과제입니다.  
제공된 Rate Monotonic(RM) 스케줄러로 RM의 한계를 실험하고, 스케줄러를 EDF(Earliest Deadline First)로 고쳐 그 한계가 사라지는지 확인합니다.

**채점용 EDF 소스는 [`submission/edf_sched.c`](submission/edf_sched.c) 한 파일입니다.** CPUlator 편집기에 그대로 붙여 넣으면 실행됩니다.

## 폴더 구조

```text
rtos-scheduler/
├── submission/edf_sched.c   # 과제 3: EDF로 고친 스케줄러 (집합 A가 설정되어 있음)
├── rm/                      # 과제 2: RM 집합 A(miss 발생), B(miss 없음)
├── baseline/rm_sched_hw.c   # 과제로 받은 원본 RM 스케줄러
├── optional/                # 선택 확장: 우선순위 역전과 상속 (EDF, RM)
├── evidence/                # 실험별 CPUlator JTAG 기록과 검증 결과
└── tools/                   # 검증 스크립트
```

## 실행 방법

1. [CPUlator RISC-V DE10-Lite](https://cpulator.01xz.net/?sys=rv32-de10-lite)를 열고 Editor의 Language를 **C**로 바꿉니다.
2. 실행할 C 파일의 내용을 전부 붙여 넣습니다.
3. Settings → Debugging Checks에서 다음 다섯 항목의 체크를 끕니다.
   - Memory access to unallocated stack space
   - Interrupt nesting too deep
   - Interrupt clobbered sp, ra, or bad return
   - Interrupt clobbered a register
   - Interrupt handler executed too long
4. **Compile and Load (F5)** → **Continue (F3)** 를 누릅니다. VGA pixel buffer와 JTAG UART에 결과가 나옵니다.

태스크 집합은 `main`의 `create_task` 네 줄로 바꿉니다. 둘째 인자가 주기(틱), `TICK_PERIOD`에 곱한 수가 실행시간(틱)입니다.

## 태스크 집합과 결과

`T/C`는 주기/실행시간(틱)입니다. 모든 태스크는 틱 0에 함께 release되고 deadline은 다음 주기의 시작입니다.

| 집합 | T1 | T2 | T3 | T4 | U | 결과 |
|---|---:|---:|---:|---:|---:|---|
| 원본 | 80/20 | 40/8 | 20/3 | 10/1 | 0.700 | RM, miss 없음 |
| A | 52/11 | 44/8 | 37/7 | 31/6 | 0.776 | RM: 52틱에 T1 miss / EDF: 156틱(3 × 52)까지 miss 없음 |
| B | 40/7 | 20/4 | 10/4 | 5/1 | 0.975 | RM, 40틱까지 miss 없음 (주기가 서로 배수) |
| C | 19/5 | 17/4 | 11/3 | 9/2 | 0.993 | EDF, 57틱(3 × 19)까지 miss 없음 (주기가 서로 배수 아님) |

- 집합 A의 U는 RM 충분조건 4(2^(1/4) − 1) ≈ 0.757보다 조금 큽니다. 31틱에 RM은 주기가 짧은 T4에 CPU를 넘겨 T1이 1틱 모자라지만, EDF는 마감이 더 이른 T1(52)을 T4(62)보다 먼저 실행해 32틱에 끝냅니다.
- 집합 C는 `submission/edf_sched.c`의 `main` 네 줄만 C 값으로 바꾼 것입니다. `python3 tools/prepare_edf_c.py > EDF-C.c`로 만들 수 있습니다.

### EDF로 바꾼 곳

`[과제 3]`으로 표시된 네 곳만 고쳤습니다.

| 위치 | 변경 |
|---|---|
| `tcb_t` | 현재 작업의 절대 마감 `deadline` 추가 |
| `create_task` | 첫 마감 = 주기 (첫 release가 틱 0) |
| `release_tasks` | 새 작업이 release될 때 `deadline = tick_count + period` |
| `higher_prio` | 마감이 이른 쪽 우선, 같으면 원본의 실행시간 → ID 순 |

miss 판정 코드는 그대로 둡니다. deadline이 주기와 같아서 주기 경계가 곧 작업의 마감이기 때문입니다.

## 선택 확장: 우선순위 역전과 deadline 상속

[`optional/edf_mutex_pi.c`](optional/edf_mutex_pi.c)는 EDF 스케줄러에 mutex 하나와 deadline 상속을 더한 파일입니다. 맨 위의 `ENABLE_INHERITANCE`를 0/1로 바꿔 비교합니다.  
mutex 소유자는 자기 마감과 대기자 마감 중 가장 이른 값으로 경쟁합니다.

| L 30/10(8틱 잠금), M 12/5, H 10/2(1틱 잠금), U = 0.95 | 상속 OFF | 상속 ON |
|---|---|---|
| 10틱에 H가 잠금을 기다릴 때 L의 유효 마감 | 30 | 20 |
| 12틱에 release된 M(마감 24) | L을 선점 | 선점하지 못함 |
| H 작업(마감 20)의 종료 | 20틱에 MISS, 22틱 END | 17틱 END |

자세한 내용은 [optional/README.md](optional/README.md)에 있습니다.

## 검증

CPUlator에서 수집한 JTAG 기록을 다음 명령으로 확인합니다. Python 3.9 이상이 필요합니다.

```sh
python3 tools/verify.py            # 7개 실험의 전환·시작·종료·miss 기록과 마감 대조
python3 tools/verify_edf_pi.py     # 상속 ON/OFF 기록에서 모든 작업의 완료 시각 재계산
python3 tools/verify_edf_edges.py  # EDF 비교·release 함수 경계 시험 (호스트 C 컴파일러 필요)
```

모든 검사를 통과했습니다.  
기록은 CPUlator JTAG UART에서 수집했습니다. 원본, RM 집합 A·B, EDF 집합 A·C, EDF 상속 ON은 CPUlator 편집기에 붙여 넣고 F5로 실행한 기록과 바이트 단위로 같았습니다.
