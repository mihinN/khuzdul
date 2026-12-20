"""Regression checks for syntax that used to lose source text or IR operands."""

import pytest

from assembler.encoder import Encoder
from assembler.error import AssemblerError, LexerError, ParserError
from assembler.ir import IRData, IRInstructions, IRLabel, OperandType
from assembler.lexer import Lexer
from assembler.parser import Parser
from assembler.symbol_table import SymbolTable
from assembler.tokens import TokensType


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


def test_repeated_tokenization_does_not_append_another_eof():
    lexer = Lexer("nop ")
    lexer.tokenize()
    assert [token.type for token in lexer.tokenize()] == [TokensType.MNEMONIC, TokensType.EOF]


def test_inline_labels_preserve_statement_order_and_positions():
    program = parse('  entry: nop ; start\nmsg: db "hi", 0\n.done: ret')
    assert [type(node) for node in program.nodes] == [
        IRLabel, IRInstructions, IRLabel, IRData, IRLabel, IRInstructions,
    ]
    assert [label.name for label in program.labels()] == ["entry", "msg", ".done"]
    assert [(op.mnemonic, op.line, op.column) for op in program.instructions()] == [
        ("NOP", 1, 10), ("RET", 3, 8),
    ]
    assert program.data()[0].values == ["hi", 0]

    symbols = SymbolTable()
    symbols.build(program)
    assert [label.offset for label in program.labels()] == [0, 1, 4]
    assert Encoder(program, symbols).encode() == b"\x90hi\x00\xc3"


def test_token_positions_start_at_first_character_including_quotes_and_comments():
    tokens = Lexer('  m: db "x;", 0 ; ok\r\n ret').tokenize()
    assert [(t.line, t.column) for t in tokens] == [
        (1, 3), (1, 6), (1, 9), (1, 13), (1, 15), (1, 17), (1, 21), (2, 2), (2, 5),
    ]
    assert tokens[2].value == "x;"
    assert "LABEL_DEF" in repr(tokens[0])


@pytest.mark.parametrize(("source", "error_type", "column"), [
    ('db "unfinished', LexerError, 4),
    ('db "unfinished\n db "next"', LexerError, 4),
    ("  @", LexerError, 3),
    ("mov eax, ]", ParserError, 10),
    ("mov eax, 1 extra", ParserError, 12),
])
def test_syntax_errors_expose_source_location_and_both_error_interfaces(source, error_type, column):
    with pytest.raises(error_type) as error:
        parse("nop\n" + source)
    assert isinstance(error.value, SyntaxError)
    assert isinstance(error.value, AssemblerError)
    assert (error.value.line, error.value.column) == (2, column)
    assert str(error.value).startswith(f"[2:{column}]")


@pytest.mark.parametrize(("suffix", "size"), [("b", 8), ("w", 16), ("d", 32), ("", 64)])
def test_extended_registers_are_not_labels(suffix, size):
    for number in range(8, 16):
        name = f"r{number}{suffix}"
        dst, src = parse(f"mov {name}, {name.upper()}").instructions()[0].operands
        for operand in (dst, src):
            assert operand.op_type == OperandType.REGISTER
            assert operand.value == name.upper()
            assert operand.size == size


def test_literal_bases_and_reserve_counts():
    program = parse("db 010, -008, 0Xff, 0O77, 0B11\nresw 0, 002, 0x3\nmov eax, -012")
    data, reserve = program.data()
    assert data.values == [10, -8, 255, 63, 3]
    assert reserve.is_reserve and reserve.values == [0, 2, 3]
    assert program.instructions()[0].operands[1].value == -12


@pytest.mark.parametrize("literal", ["0x", "0b", "0o", "0xG", "0b102", "0O78", "0xffZZ", "1abc"])
def test_invalid_literals_are_not_truncated_or_split(literal):
    with pytest.raises(LexerError):
        Lexer(f"db {literal}").tokenize()


@pytest.mark.parametrize("source", [
    "db 1, bad, 2", "db 1 2", "db 1,,2", "db ,2", "dw 1, ; missing",
    "resb", "resw -1", 'resd "3"', "resq 2, -1",
    "mov eax 42", "mov eax, 1 + 2", "org", "org abc", "org 1,2",
])
def test_incomplete_or_trailing_syntax_fails_instead_of_emitting_partial_data(source):
    with pytest.raises(ParserError):
        parse(source)


@pytest.mark.parametrize(("address", "expected"), [
    ("-8", (None, None, 1, -8)),
    ("-8 + r12", ("R12", None, 1, -8)),
    ("r9*4 - 8", (None, "R9", 4, -8)),
    ("r9*4 + r12 + 008", ("R12", "R9", 4, 8)),
    ("r12 + r9*4 + 8", ("R12", "R9", 4, 8)),
    ("rip - 8", ("RIP", None, 1, -8)),
])
def test_memory_terms_are_preserved(address, expected):
    mem = parse(f"mov rax, [{address}]").instructions()[0].operands[1]
    assert (mem.base, mem.index, mem.scale, mem.disp) == expected


@pytest.mark.parametrize("address", [
    "", "rax - rbx", "rax + rbx + rcx", "rbx*2 + rcx*4", "rax +",
    "rip + rcx", "rax + rip", "rip*4", "r9*2 + rip",
])
def test_invalid_addresses_do_not_drop_terms(address):
    with pytest.raises(ParserError):
        parse(f"mov rax, [{address}]")
