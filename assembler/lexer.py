from assembler.error import LexerError
from assembler.tokens import Tokens, TokensType
from isa.registers import Registers

_R = Registers()
REGISTERS_CONTROL    = _R.CONTROL
REGISTERS_DATA       = _R.R_8 + _R.R_16 + _R.R_32 + _R.R_64
REGISTER_FLAGS       = _R.FLAGS + _R.RFLAGS
REGISTER_VECTOR      = _R.SIMD + _R.AVX + _R.FPC
INSTRUCTION_POINTERS = _R.IP_16 + _R.IP_32 + _R.IP_64
SEGMENTS             = _R.SEGMENT
ELB                  = _R.ELB

ALL_REGISTERS = set(
    REGISTERS_CONTROL    +
    REGISTERS_DATA       +
    REGISTER_FLAGS       +
    REGISTER_VECTOR      +
    INSTRUCTION_POINTERS +
    SEGMENTS             +
    ELB
)

SIZE = {"BYTE", "WORD", "DWORD", "QWORD"}

_PUNCTUATION = {
    "[": TokensType.LBRACKET, "]": TokensType.RBRACKET,
    "+": TokensType.PLUS, "-": TokensType.MINUS, "*": TokensType.STAR,
    ",": TokensType.COMMA, ":": TokensType.COLON,
}

_BASE_DIGITS = {
    "x": "0123456789abcdefABCDEF",
    "b": "01",
    "o": "01234567",
}

DIRECTIVES = {
    "BITS", "SECTION", "GLOBAL", "EXTERN",
    "DB", "DW", "DD", "DQ",
    "RESB", "RESW", "RESD", "RESQ",
    "EQU", "TIMES", "ALIGN", "ORG",
    # TODO: STRUC, ENDSTRUC, MACRO, ENDMACRO
    # TODO: %IF %ELSE %ENDIF %INCBIN %WARNING %ERROR
    # TODO: %DEFINE %INCLUDE
    # CHECK: list_of_directives.txt
}


class Lexer:
    def __init__(self, source: str):
        self.source = source
        self.position = 0
        self.line = 1
        self.column = 1
        self.tokens = []

    def tokenize(self) -> list[Tokens]:
        if self.tokens and self.tokens[-1].type == TokensType.EOF:
            return self.tokens
        while True:
            while self._peek() in " \t":
                self._peek_advance()
            self._token_column = self.column
            if self._at_end():
                self._add(TokensType.EOF, "")
                return self.tokens
            self._scan_token()

    def _scan_token(self):
        ch = self._peek()

        if ch in _PUNCTUATION:
            self._add(_PUNCTUATION[ch], self._peek_advance())
        elif ch == ";":
            self._comment()
        elif ch in "\r\n":
            self._newline()
        elif ch == '"':
            self._string()
        elif ch.isdecimal():
            self._number()
        elif ch.isalpha() or ch in "_.":
            self._identifier()
        else:
            raise LexerError(f"unexpected '{ch}'", self.line, self.column)

    def _comment(self):
        start = self.position
        while not self._at_end() and self._peek() not in "\r\n":
            self._peek_advance()
        self._add(TokensType.COMMENTS, self.source[start:self.position])

    def _newline(self):
        if self._peek_advance() == "\r" and self._peek() == "\n":
            self._peek_advance()
        self._add(TokensType.NEWLINE, "\n")
        self.line += 1
        self.column = 1

    def _string(self):
        self._peek_advance()                     # skip opening "
        start = self.position
        while not self._at_end() and self._peek() not in '"\r\n':
            self._peek_advance()
        if self._peek() != '"':
            raise LexerError("unterminated string", self.line, self._token_column)
        value = self.source[start:self.position]
        self._peek_advance()                     # skip closing "
        self._add(TokensType.STRING, value)

    def _number(self):
        start = self.position
        prefix = self._peek_next().lower()

        if self._peek() == "0" and prefix in _BASE_DIGITS:
            self._peek_advance()
            self._peek_advance()
            digits = _BASE_DIGITS[prefix]
            if self._peek() not in digits:
                raise LexerError(f"expected digits after 0{prefix}", self.line, self._token_column)
            while self._peek() in digits:
                self._peek_advance()
        else:
            while self._peek().isdecimal():
                self._peek_advance()
            if self._peek() == "." and self._peek_next().isdecimal():
                self._peek_advance()
                while self._peek().isdecimal():
                    self._peek_advance()
                self._add(TokensType.FLOAT, self.source[start:self.position])
                return

        # Do not split a malformed literal such as 0b102 into two integers.
        if self._peek().isalnum() or self._peek() == "_":
            raise LexerError(f"invalid digit '{self._peek()}' in integer", self.line, self.column)
        self._add(TokensType.INTEGER, self.source[start:self.position])

    def _identifier(self):
        """Preserve label spelling and normalize other identifiers for lookup."""
        start = self.position
        while not self._at_end() and (
            self._peek().isalnum() or self._peek() in "_$."
        ):
            self._peek_advance()
        value = self.source[start:self.position]
        upper = value.upper()

        if upper in ALL_REGISTERS:
            self._add(TokensType.REGISTER, upper)
        elif upper in SIZE:
            self._add(TokensType.SIZE_HINT, upper)
        elif upper in DIRECTIVES:
            self._add(TokensType.DERECTIVE, upper)
        elif self._peek() == ":":
            self._peek_advance()
            self._add(TokensType.LABEL_DEF, value)
        else:
            self._add(TokensType.MNEMONIC, upper)

    def _add(self, kind: TokensType, value: str):
        self.tokens.append(Tokens(kind, value, self.line, self._token_column))

    def _peek(self):
        return "\0" if self._at_end() else self.source[self.position]

    def _peek_next(self):
        if self.position + 1 >= len(self.source):
            return "\0"
        return self.source[self.position + 1]

    def _peek_advance(self):
        ch = self.source[self.position]
        self.position += 1
        self.column += 1
        return ch

    def _at_end(self):
        return self.position >= len(self.source)
