ENTRY(_start)
SECTIONS {
  . = 0x00010000;
  TEXT_START = .;
  .image : {
    *(.text)
    . = ALIGN(16);
    _data_start = .;
    *(.data)
  } = 0x00
  .bss ALIGN(16) (NOLOAD) : {
    _bss_start = .;
    *(.bss)
    _bss_end = .;
  }
  _stack_top = 0x00040000;
}
