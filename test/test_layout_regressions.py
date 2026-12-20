"""Check symbol offsets against the flat binary emitted by the full pipeline."""

import pytest

from assembler.encoder import Encoder
from assembler.error import EncoderError, SymbolError
from assembler.ir import IRDirectives, IRProgram
from assembler.lexer import Lexer
from assembler.parser import Parser
from assembler.symbol_table import SymbolTable


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


@pytest.mark.parametrize("instruction", [
    "xor eax, 0xff",
    "add ax, 1",
    "mov eax, [rcx*4]",
    "mov rax, [rsi*2 + 8]",
    "mov eax, [ebx + ecx*4 + 8]",
    "mov r8b, 1",
    "mov r9d, [r12 + r10*4 + 128]",
    "call r11",
])
def test_forward_jump_skips_exactly_one_instruction(instruction):
    program = parse(f"jmp done\n{instruction}\ndone:\nret\n")
    symbols = SymbolTable(base_address=0x400000)
    symbols.build(program)
    code = Encoder(program, symbols).encode()

    assert code[0] == 0xE9 and code[-1] == 0xC3
    body_length = len(code) - 6  # Exclude the near jump and RET.
    assert body_length > 0
    assert int.from_bytes(code[1:5], "little", signed=True) == body_length
    assert symbols.offset_of("done") == 0x400000 + len(code) - 1


def test_absolute_and_relative_labels_across_mixed_code_and_data():
    program = parse("""
        org 0x1000
        entry:
            mov rsi, msg
            call finish
        msg:
            db "é", 0
            dw 0x1234
            resd 2
        finish:
            jne entry
            ret
    """)
    symbols = SymbolTable()
    symbols.build(program)
    code = Encoder(program, symbols).encode()

    data = "é".encode("utf-8") + b"\x00\x34\x12" + bytes(8)
    assert symbols.offset_of("msg") == 0x1000 + 10 + 5
    assert symbols.offset_of("finish") == 0x1000 + 15 + len(data)
    assert code[:10] == b"\x48\xbe" + (0x1000 + 15).to_bytes(8, "little")
    assert code[10:15] == b"\xe8" + len(data).to_bytes(4, "little")
    assert code[15:-7] == data
    assert code[-7:-5] == b"\x0f\x85"
    assert int.from_bytes(code[-5:-1], "little", signed=True) == 1 - len(code)
    assert code[-1] == 0xC3


def test_repeat_build_and_encode_reset_all_per_program_state():
    program = parse("global entry\nextern other\norg 0x1000\nentry:\nloop entry\n")
    symbols = SymbolTable(base_address=0x2000)
    symbols.build(program)
    encoder = Encoder(program, symbols)
    assert encoder.encode() == b"\xe2\xfe"
    assert encoder.encode() == b"\xe2\xfe"

    symbols.build(program)
    assert symbols.offset_of("entry") == 0x1000
    assert symbols.lookup("entry").is_global
    assert symbols.lookup("other").is_extern

    symbols.build(parse("next:\nnop\n"))
    assert symbols.base_address == symbols.offset_of("next") == 0x2000
    assert set(symbols.symbols) == {"NEXT"}
    assert not symbols.globals and not symbols.externs


@pytest.mark.parametrize("args", [[], ["bad"], [-1], [0, 1]])
def test_invalid_org_in_ir_reports_directive_location(args):
    program = IRProgram()
    program.add(IRDirectives("ORG", args, line=2, column=3))
    with pytest.raises(SymbolError, match="ORG") as error:
        SymbolTable().build(program)
    assert (error.value.line, error.value.column) == (2, 3)


@pytest.mark.parametrize("prefix", ["entry:", "nop", "resw 1"])
def test_misplaced_org_reports_directive_location(prefix):
    program = parse(f"{prefix}\norg 0x2000")
    with pytest.raises(SymbolError, match="ORG") as error:
        SymbolTable().build(program)
    assert error.value.line == 2
    assert error.value.column == program.directives()[-1].column


@pytest.mark.parametrize(("instruction", "size"), [
    ("test eax, eax", 2),
    ("adc eax, ebx", 2),
    ("bt eax, 3", 4),
    ("unknown eax", 4),
])
def test_symbol_only_instructions_still_fail_at_encoding(instruction, size):
    program = parse(f"{instruction}\nend:\n")
    symbols = SymbolTable()
    symbols.build(program)
    assert symbols.offset_of("end") == size
    with pytest.raises(EncoderError):
        Encoder(program, symbols).encode()
