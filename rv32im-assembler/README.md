# RV32IM 어셈블러

RV32IM 어셈블리 소스(`.s`)를 CPUlator의 RISC-V DE10-Lite에서 실행할 수 있는 바이너리(`.bin`)로 변환합니다.  
함께 생성되는 리스팅 파일(`.lst`)에서는 명령어별 주소와 기계어, 심볼 테이블을 확인할 수 있습니다.

## 폴더 구조

```text
rv32im-assembler/
├── assembler.py       # 실행 진입점, 주소 계산, 파일 출력
├── rv32.py            # 가상 명령 확장과 명령어 인코딩
├── expressions.py     # 상수, 라벨, 산술식 해석
├── docs/              # 구현 설명, 영상별 실행 방법, 구현·검증 프롬프트
├── examples/          # 네 예제의 어셈블리 소스
├── results/           # 예제별 바이너리(.bin)와 리스팅(.lst)
└── tests/             # Unit test와 GNU 어셈블러 비교 스크립트
```

## 실행 방법

`assembler.py`가 있는 폴더에서 스톱워치 예제를 다음과 같이 어셈블합니다.

```sh
python3 assembler.py examples/asm_example1.s -o prog.bin
```

현재 폴더에 `prog.bin`과 `prog.lst`가 생깁니다.  
`-o`를 생략하면 입력 파일과 같은 폴더에 `asm_example1.bin`과 `asm_example1.lst`가 생깁니다.

CPUlator에서 `prog.bin`을 `0x00010000`에 로드하고 프로그램 카운터(`pc`)를 같은 주소로 설정합니다.  
**Continue**를 누른 뒤 KEY0을 눌렀다 떼면 스톱워치가 시작됩니다.  
[cpulator](https://cpulator.01xz.net/?sys=rv32-de10-lite) · [예제 실행 방법](docs/DEMO.md)

## 예제

| 소스 | 동작 |
|---|---|
| [스톱워치](examples/asm_example1.s) | KEY0으로 스톱워치를 시작하거나 멈추고 KEY1으로 시간을 초기화합니다. |
| [반응 속도 측정기](examples/asm_example2.s) | LEDR9가 켜진 뒤 KEY0을 뗄 때까지 걸린 시간을 HEX와 JTAG UART에 표시합니다. |
| [공 튀기기](examples/asm_example3.s) | VGA 화면에서 튕기는 공의 속도는 SW2~0으로, 색은 KEY0으로 바꿉니다. |
| [UART 명령 해석기](examples/asm_example4.s) | JTAG UART에 명령을 입력해 LED와 HEX를 제어하고 스위치 값을 읽습니다. |

이미 어셈블한 스톱워치 예제를 실행하려면 CPUlator에서 `results/asm_example1/prog.bin`을 불러옵니다.

## Unit test 결과

다음 명령으로 명령어 인코딩과 오류 처리, 네 예제의 어셈블 결과를 확인합니다.

```sh
python3 -m unittest discover -s tests -v
```

12개 테스트를 모두 통과했습니다.

GNU RISC-V Binutils가 설치되어 있으면 다음 명령으로 바이너리와 심볼 값을 대조할 수 있습니다.

```sh
python3 tests/compare_gnu.py
```

[어셈블러 구현과 검증 과정](docs/IMPLEMENTATION.md) · [구현·검증에 사용한 프롬프트](docs/PROMPT.md)
