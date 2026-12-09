# 선택 실험 — 우선순위 역전과 상속

## EDF + deadline 상속 (`edf_mutex_pi.c`)

`submission/edf_sched.c`에 다음을 더했다. 바꾸는 값은 맨 위 `ENABLE_INHERITANCE` 한 줄이다.

- `T_BLOCKED` 상태, `mtx_owner`, `mutex_lock`/`mutex_unlock`. 블록된 태스크는 `pick_task` 후보에서 빠진다.
- `eff_deadline(id)`: 소유자면 자기 마감과 블록된 대기자 마감 중 가장 이른 값. `higher_prio`가 비교 때마다 계산하므로 복구 코드가 없다.
- `mutex_unlock`은 마감이 가장 이른 대기자에게 소유권을 넘기고 `yield`한다.
- 임계 구간 길이는 커널이 실제 CPU 틱마다 줄이는 `remain`으로 잰다.

| 실측 (CPUlator F5) | 상속 OFF | 상속 ON |
|---|---|---|
| 10틱 H 블록 시 L 유효 마감 | 30 | 20 |
| 12틱 M(마감 24) | L 선점, [12,17) 실행 | 선점 못 함 |
| L 잠금 해제 | 20 | 15 |
| H 둘째 작업 (마감 20) | MISS 1, END 22 | END 17 |
| 0~60틱 마감 도래 작업 | 12개 중 1 miss | 13개 모두 충족 |

검증: `python3 tools/verify_edf_pi.py`, 증거 `evidence/edf-pi-off/`, `evidence/edf-pi-on/`.

## RM 단발 실험 (`rm_mutex_pi.c`)

낮은 우선순위 L이 쥔 mutex를 높은 우선순위 H가 기다리는 동안, 그 mutex를 쓰지 않는 중간 우선순위 M이 L의 실행을 늦출 수 있다. 소유자에게 대기자의 우선순위를 잠시 상속하면 L이 임계 구간을 마칠 수 있다. 이 사례에는 실제 대기자 한 명의 우선순위만 알면 되며, 모든 작업의 자원 사용 목록이나 사전 우선순위 천장이 필요하지 않다. [Sha, Rajkumar, Lehoczky (1990)](https://doi.org/10.1109/12.57058)

## 한 번씩 release하는 입력

| 역할 / ID | release | 기본 주기(우선순위 키) | 절대 마감 | CPU 예산 | 공유 자원 |
|---|---:|---:|---:|---:|---|
| L / 1 | 0 | 30 | 30 | 6 | 처음 4 CPU틱을 보유하고 풀며, 이후 2틱 실행 |
| M / 2 | 2 | 12 | 14 | 5 | 사용하지 않음 |
| H / 3 | 1 | 6 | 7 | 2 | 시작 시 잠금을 요청하고 인계 뒤 2틱 실행 |

작은 주기 값이 높은 우선순위이다. 두 실행에서 바꾸는 값은 `ENABLE_INHERITANCE` 한 개다. 0틱에 L이 잠근 뒤 1틱에 H가 선점하고 곧바로 블록한다. 이때 H는 완전한 CPU틱을 소비하지 않는다. 2틱에 M이 준비된다.

| 실측 | 상속 OFF | 상속 ON |
|---|---|---|
| [시작, 끝) CPU 소유 구간 | L [0,2), M [2,7), L [7,9), H [9,11), L [11,13) | L [0,4), H [4,6), M [6,11), L [11,13) |
| L의 유효 주기 | 블록 때 30, 9틱 unlock 후 30 | 블록 때 30 → 6, 4틱 unlock 때 6 → 30 |
| H 대기, 응답, 완료 | 9−1 = 8틱, 11−1 = 10틱, END 11 | 4−1 = 3틱, 6−1 = 5틱, END 6 |
| H 마감 7 | 7틱에 MISS 1. 4틱 늦음 | 6틱 완료. 1틱 여유 |
| M / L 완료 | 7 / 13 | 11 / 13 |

OFF의 추가 대기 5틱은 M의 예산과 같다. ON에서도 H는 L의 남은 임계 구간 3틱을 기다린다. L의 나머지 2틱은 두 경우 모두 11~13에 실행된다. 특히 ON에서 H가 끝난 6틱에는 M이 L보다 먼저 실행되어 우선순위 복구가 다음 선택에도 반영된 것을 볼 수 있다.

## 코드에서 찾을 곳

- `mutex_lock`은 인터럽트 상태를 저장하고, 비어 있으면 소유권을 준다. 이미 소유자가 있으면 호출자를 `T_BLOCKED`로 두고 대기자 ID를 기록한다. ON에서는 소유자의 `effective_period`를 더 높은 값의 우선순위로 바꾼다. 인터럽트를 복원하고 `yield`한다.
- `pick_task`는 READY/RUNNING만 검사한다. `higher_prio`는 선택 실험에서 `effective_period`가 작은 태스크를 먼저 고른다. `mutex_unlock`은 소유자의 기본 주기 복구, 소유권 직접 인계, 대기자 READY 전환을 한 임계 구간에서 수행한다.
- 타이머가 현재 태스크의 `remain`만 차감한다. L은 이 값으로 임계 구간 4틱을 잰다. `release_tasks`는 역할별 최초 release와 절대 마감에서의 잔여 예산을 검사한다.
- 지원 범위는 단일 코어, 고유한 세 기본 우선순위, 비재귀 mutex 하나, 소유자 한 명과 최대 대기자 한 명이다. 태스크는 자기 잠금만 해제한다. 다중 대기자, 중첩 잠금, 전이적 상속, 교착 방지, EDF 자원 공유는 구현 범위 밖이다.

## 재현과 자동 판정

1. 실제 CPUlator에서 `optional/rm_mutex_pi.c`를 C로 연다. README의 다섯 검사를 끈다. OFF는 파일 상단의 `#define ENABLE_INHERITANCE 1`을 0으로 바꿔 F5·F3, ON은 1로 되돌려 다시 F5·F3한다.
2. VGA 세 행은 위부터 L, M, H다. UART에서 `[0001] BLOCK 3 ON OWNER 1` → OFF `[0009]` / ON `[0004] HANDOFF 1 TO 3` → H의 END → `[0013] CONTEXT SWITCH TO 0`까지 본다. ON에서 `[0004] UNLOCK 1 FROM PERIOD 6`와 `RESTORE 1 BASE PERIOD 30`이 같은 경계인지 확인한다.
3. 루트의 `python3 tools/verify.py`는 두 실행의 생성·release·블록·인계·복구·완료·마감 기록 순서와 13개의 CPU 소유 구간을 검사한다. 입력과 모든 이벤트는 `evidence/pi-off/`, `evidence/pi-on/`에 있다.
4. 본인 설명에서는 OFF에서 H가 실행하지 못한 직접 원인과, M이 H의 대기시간에 5틱을 더한 간접 원인을 VGA의 서로 다른 행으로 지적한다. ChatGPT/Codex의 코드·검증·문서 지원을 고지한다.
