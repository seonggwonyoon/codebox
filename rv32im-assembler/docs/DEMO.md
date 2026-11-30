# CPUlator에서 예제 실행하기

## 프로그램 불러오기

`assembler.py`가 있는 폴더에서 실행할 예제를 어셈블합니다.

```sh
python3 assembler.py examples/asm_example1.s
python3 assembler.py examples/asm_example4.s
```

`examples/asm_example1.bin`은 스톱워치, `examples/asm_example4.bin`은 UART 명령 해석기입니다.  
두 프로그램 모두 같은 주소에서 실행하므로 예제를 바꿀 때는 새 CPUlator 탭에서 불러옵니다.  
[cpulator](https://cpulator.01xz.net/?sys=rv32-de10-lite)

1. **File → Load/Save Memory…**에서 **Format**을 **Raw**로 선택합니다.
2. **Load → Start address**에 `00010000`을 입력하고 **Load from file…**에서 실행할 `.bin` 파일을 엽니다.
3. **Registers**의 `pc`에 `00010000`을 입력하고 Enter를 누릅니다.
4. **Continue (F3)**를 눌러 실행합니다.

## 영상 1. 스톱워치

KEY0을 눌렀다 떼면 LEDR0이 켜지고 HEX5~0에 경과 시간이 표시됩니다.  
KEY0을 다시 눌렀다 떼면 시간이 멈춥니다.  
KEY1을 눌렀다 떼면 표시가 `00:00.00`으로 돌아갑니다.

## 영상 2. UART 명령 해석기

JTAG UART 터미널에 명령을 한 줄씩 입력하고 Enter를 누릅니다.

| 입력 | 확인할 동작 |
|---|---|
| `HELP` | 사용할 수 있는 명령과 인자가 표시됩니다. |
| `LED 0x155` | LED 8·6·4·2·0이 켜집니다. |
| `HEX 1234` | HEX3~0에 `1234`가 표시됩니다. |
| `SW` | SW2와 SW0만 켠 상태라면 `SW9-0 = 0x5 (5)`가 출력됩니다. |
| `TIMER 500` | LEDR9가 500ms마다 켜졌다 꺼지며 하위 LED는 설정한 값을 유지합니다. |
| `TIMER 0` | 타이머가 멈추고 `timer stopped`가 출력됩니다. |
