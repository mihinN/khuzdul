"""Recursive-descent parser for the assembler's line-oriented syntax."""

from assembler.error import ParserError
from assembler.tokens import Tokens, TokensType
from assembler.ir import (
    IRProgram, IRInstructions, IRLabel, IRData, IRDirectives,
    Operand, OperandType, OperandSize, REGISTER_SIZE,
)

_LINE_END = (TokensType.NEWLINE, TokensType.COMMENTS, TokensType.EOF)
_DATA_SIZES = {
    "DB": OperandSize.BYTE,  "RESB": OperandSize.BYTE,
    "DW": OperandSize.WORD,  "RESW": OperandSize.WORD,
    "DD": OperandSize.DWORD, "RESD": OperandSize.DWORD,
    "DQ": OperandSize.QWORD, "RESQ": OperandSize.QWORD,
}


class Parser:
    def __init__(self, tokens: list):
        self.tokens   = tokens
        self.position = 0
        self.program  = IRProgram()

    def parse(self) -> IRProgram:
        while not self._at_end():
            node = self._parse_line()
            if node is not None:
                self.program.add(node)
        return self.program

    def _parse_line(self):
        tok = self._peek()
        if tok.type in (TokensType.NEWLINE, TokensType.COMMENTS):
            self._peek_advance()
            return None

        # A label only consumes its own token. The next iteration handles
        # any instruction or directive on the same line.
        if tok.type == TokensType.LABEL_DEF:
            self._peek_advance()
            return IRLabel(tok.value, line=tok.line, column=tok.column)

        if tok.type == TokensType.DERECTIVE:
            node = self._parse_directive()
        elif tok.type == TokensType.MNEMONIC:
            node = self._parse_instructions()
        else:
            raise ParserError(f"unexpected token {tok.value!r}", tok.line, tok.column)

        tail = self._peek()
        if tail.type not in _LINE_END:
            raise ParserError(f"unexpected trailing token {tail.value!r}", tail.line, tail.column)
        return node

    def _parse_directive(self):
        tok = self._consume(TokensType.DERECTIVE)
        if tok.value in _DATA_SIZES:
            return self._parse_data(tok.value, tok.line)
        if tok.value in ("ORG", "BITS"):
            args = [self._parse_integer()]
        else:
            args = []
            while self._peek().type not in _LINE_END:
                args.append(self._parse_directive_arg())
                if self._match(TokensType.COMMA) and self._peek().type in _LINE_END:
                    end = self._peek()
                    raise ParserError("expected directive argument", end.line, end.column)
        return IRDirectives(tok.value, args, line=tok.line, column=tok.column)

    def _parse_data(self, directive: str, line: int):
        is_reserve = directive.startswith("RES")
        values = []
        while True:
            if is_reserve:
                # Counts are unsigned literals. Negative counts would move
                # subsequent labels backwards without emitting any bytes.
                values.append(self._parse_integer())
            elif self._peek().type == TokensType.STRING:
                values.append(self._peek_advance().value)
            else:
                values.append(self._parse_integer(signed=True))
            if not self._match(TokensType.COMMA):
                break

        return IRData(
            label=None,
            size=_DATA_SIZES[directive],
            values=values,
            line=line,
            is_reserve=is_reserve,
        )

    def _parse_directive_arg(self):
        tok = self._peek()
        if tok.type == TokensType.INTEGER:
            return self._parse_integer()
        if tok.type in (TokensType.STRING, TokensType.MNEMONIC, TokensType.REGISTER):
            return self._peek_advance().value
        raise ParserError(f"unexpected directive argument {tok.value!r}", tok.line, tok.column)

    def _parse_instructions(self) -> IRInstructions:
        tok = self._consume(TokensType.MNEMONIC)
        operands = []
        if self._peek().type not in _LINE_END:
            operands.append(self._parse_operand())
            while self._match(TokensType.COMMA):
                operands.append(self._parse_operand())
        return IRInstructions(tok.value, operands, line=tok.line, column=tok.column)

    def _parse_operand(self) -> Operand:
        """
        operand types:
            EAX              ->  REGISTER
            0xFF             ->  IMMEDIATE
            -1               ->  IMMEDIATE  (negative)
            _start           ->  LABEL_REF
            [EBX]            ->  MEMORY
            [EBX+ECX*4+8]    ->  MEMORY
            DWORD [EBX]      ->  MEMORY  with size hint
            DWORD PTR [EBX]  ->  MEMORY  with size hint
        """
        tok = self._peek()
        # register
        if tok.type == TokensType.REGISTER:
            self._peek_advance()
            size = REGISTER_SIZE.get(tok.value, OperandSize.NONE)
            return Operand(OperandType.REGISTER, tok.value, size)

        if tok.type in (TokensType.INTEGER, TokensType.MINUS):
            value = self._parse_integer(signed=True)
            return Operand(OperandType.IMMEDIATE, value, self._imm_size(value))

        if tok.type in (TokensType.SIZE_HINT, TokensType.LBRACKET):
            return self._parse_memory_operand()

        # label reference  -> jmp _start / call printf
        if tok.type == TokensType.MNEMONIC:
            self._peek_advance()
            return Operand(OperandType.LABEL_REF, tok.value, OperandSize.NONE)

        raise ParserError(f"unexpected operand {tok.value!r}", tok.line, tok.column)

    def _parse_memory_operand(self) -> Operand:
        """Read a base, a scaled index, and signed displacements in source order."""
        size = OperandSize.NONE
        if self._peek().type == TokensType.SIZE_HINT:
            hint_map = {
                "BYTE":  OperandSize.BYTE,
                "WORD":  OperandSize.WORD,
                "DWORD": OperandSize.DWORD,
                "QWORD": OperandSize.QWORD,
            }
            size = hint_map[self._peek_advance().value]
            if self._peek().type == TokensType.MNEMONIC and self._peek().value == "PTR":
                self._peek_advance()

        self._consume(TokensType.LBRACKET)
        mem = Operand(OperandType.MEMORY, None, size)
        while True:
            sign = 1
            if self._match(TokensType.MINUS):
                sign = -1
            else:
                self._match(TokensType.PLUS)

            tok = self._peek()
            if tok.type == TokensType.INTEGER:
                mem.disp += sign * self._parse_integer()
            elif tok.type == TokensType.REGISTER:
                if sign < 0:
                    raise ParserError("cannot subtract an address register", tok.line, tok.column)
                self._parse_address_register(mem)
            else:
                raise ParserError("expected address register or displacement", tok.line, tok.column)

            if self._peek().type not in (TokensType.PLUS, TokensType.MINUS):
                break
        self._consume(TokensType.RBRACKET)
        mem.is_rip_relative = mem.base == "RIP"
        return mem

    def _parse_address_register(self, mem: Operand):
        tok = self._consume(TokensType.REGISTER)
        scaled = self._match(TokensType.STAR)
        if mem.base == "RIP" or (tok.value == "RIP" and (scaled or mem.base or mem.index)):
            raise ParserError("RIP only allows a numeric displacement", tok.line, tok.column)

        if not scaled and mem.base is None:
            mem.base = tok.value
        elif mem.index is None:
            mem.index = tok.value
            if scaled:
                mem.scale = self._parse_integer()
        else:
            raise ParserError("too many address registers or indexes", tok.line, tok.column)

    def _parse_integer(self, signed: bool = False) -> int:
        negative = signed and self._match(TokensType.MINUS)
        tok = self._consume(TokensType.INTEGER)
        # Without an explicit prefix, a leading zero still means decimal.
        base = 0 if tok.value[:2].lower() in ("0x", "0b", "0o") else 10
        try:
            value = int(tok.value, base)
        except ValueError as exc:
            raise ParserError("invalid integer literal", tok.line, tok.column) from exc
        return -value if negative else value

    def _imm_size(self, value: int) -> int:
        if -128        <= value <= 255:        return OperandSize.BYTE
        if -32768      <= value <= 65535:      return OperandSize.WORD
        if -2147483648 <= value <= 4294967295: return OperandSize.DWORD
        return OperandSize.QWORD

    def _peek(self) -> Tokens:
        return self.tokens[self.position]

    def _peek_advance(self) -> Tokens:
        tok = self._peek()
        if not self._at_end():
            self.position += 1
        return tok

    def _match(self, expected: TokensType) -> bool:
        if self._peek().type != expected:
            return False
        self._peek_advance()
        return True

    def _consume(self, expected: TokensType) -> Tokens:
        tok = self._peek()
        if tok.type != expected:
            raise ParserError(
                f"expected {expected.name}, got {tok.value!r} ({tok.type.name})",
                tok.line, tok.column,
            )
        return self._peek_advance()

    def _at_end(self) -> bool:
        return self._peek().type == TokensType.EOF
