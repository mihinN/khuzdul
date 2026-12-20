"""Encode x86-64 instructions and data into a flat binary."""

from __future__ import annotations

from typing import TYPE_CHECKING

from assembler.error import EncoderError
from assembler.ir import (
    IRData, IRInstructions, IRProgram, Operand, OperandSize, OperandType,
    REGISTER_SIZE,
)

if TYPE_CHECKING:
    from assembler.symbol_table import SymbolTable


# **** Register Encoding Tables ****

REG8 = {
    "AL": 0,  "CL": 1,  "DL": 2,   "BL": 3,
    "AH": 4,  "CH": 5,  "DH": 6,   "BH": 7,
    # extended 8-bit (require REX prefix)
    "SPL": 4, "BPL": 5, "SIL": 6,  "DIL": 7,
    "R8B": 8, "R9B": 9, "R10B": 10,"R11B": 11,
    "R12B":12,"R13B":13,"R14B": 14,"R15B": 15,
}

REG16 = {
    "AX": 0,  "CX": 1,  "DX": 2,   "BX": 3,
    "SP": 4,  "BP": 5,  "SI": 6,   "DI": 7,
    "R8W": 8, "R9W": 9, "R10W":10, "R11W":11,
    "R12W":12,"R13W":13,"R14W": 14,"R15W":15,
}

REG32 = {
    "EAX": 0, "ECX": 1, "EDX": 2,  "EBX": 3,
    "ESP": 4, "EBP": 5, "ESI": 6,  "EDI": 7,
    "R8D": 8, "R9D": 9, "R10D":10, "R11D":11,
    "R12D":12,"R13D":13,"R14D": 14,"R15D":15,
}

REG64 = {
    "RAX": 0, "RCX": 1, "RDX": 2,  "RBX": 3,
    "RSP": 4, "RBP": 5, "RSI": 6,  "RDI": 7,
    "R8":  8, "R9":  9, "R10": 10, "R11": 11,
    "R12":12, "R13":13, "R14": 14, "R15": 15,
}

ALLREGS = REG8 | REG16 | REG32 | REG64
_LOW_REX = {"SPL", "BPL", "SIL", "DIL"}
_HIGH_BYTE = {"AH", "CH", "DH", "BH"}


def _reg_enc(name: str) -> int:
    """return register encoding masked to 3 bits for ModRM"""
    return _reg_num(name) & 0x7


def _reg_num(name: str) -> int:
    """return full register number (0-15) including extended"""
    n = name.upper()
    if n in ALLREGS:
        return ALLREGS[n]
    raise EncoderError(f"unknown register '{name}'")


def _is_extended(name: str | None) -> bool:
    return name is not None and _reg_num(name) >= 8


class EncodedInstructions:
    """One instruction split into fields in x86 encoding order."""

    def __init__(self):
        self.legacy_prefix = b""
        self.rex           = b""
        self.opcode        = b""
        self.modrm         = b""
        self.sib           = b""
        self.displacement  = b""
        self.immediate     = b""

    def to_bytes(self) -> bytes:
        code = (
            self.legacy_prefix +
            self.rex           +
            self.opcode        +
            self.modrm         +
            self.sib           +
            self.displacement  +
            self.immediate
        )
        if len(code) > 15:
            raise EncoderError(
                f"instruction exceeds 15 byte limit: {len(code)} bytes"
            )
        return code

    def __repr__(self):
        return f"Encoded({self.to_bytes().hex()})"


EncodedInstruction = EncodedInstructions


# **** Encoding Each Slot ****

def encode_legacy_prefix(
    operand_size_override: bool = False,
    address_size_override: bool = False,
    lock:  bool = False,
    rep:   bool = False,
    repne: bool = False,
) -> bytes:
    prefix = b""
    if lock:                  prefix += b"\xF0"
    if repne:                 prefix += b"\xF2"
    if rep:                   prefix += b"\xF3"
    if operand_size_override: prefix += b"\x66"
    if address_size_override: prefix += b"\x67"
    return prefix


def encode_rex(
    w: bool = False,   # 64-bit operand size       — bit 3 → 0x08
    r: bool = False,   # extends ModRM reg field   — bit 2 → 0x04
    x: bool = False,   # extends SIB index field   — bit 1 → 0x02
    b: bool = False,   # extends ModRM r/m or base — bit 0 → 0x01
) -> bytes:
    if not (w or r or x or b):
        return b""
    byte = 0x40         # 0100 0000 — REX base
    if w: byte |= 0x08
    if r: byte |= 0x04
    if x: byte |= 0x02
    if b: byte |= 0x01
    return bytes([byte])


def encode_modrm(mod: int, reg: int, rm: int) -> bytes:
    """
    mod : 2 bits  00=mem  01=mem+disp8  10=mem+disp32  11=reg
    reg : 3 bits  register or opcode extension /0-/7
    rm  : 3 bits  register or memory base
    """
    assert 0 <= mod <= 3, f"mod out of range: {mod}"
    assert 0 <= reg <= 7, f"reg out of range: {reg}"
    assert 0 <= rm  <= 7, f"rm out of range: {rm}"
    return bytes([(mod << 6) | (reg << 3) | rm])


def encode_sib(scale: int, index: int, base: int) -> bytes:
    """
    scale: 1/2/4/8 → encoded as 0/1/2/3
    index: 3 bits
    base:  3 bits
    """
    scale_enc = {1: 0, 2: 1, 4: 2, 8: 3}
    if scale not in scale_enc:
        raise EncoderError(f"invalid SIB scale: {scale}")
    return bytes([(scale_enc[scale] << 6) | (index << 3) | base])


def encode_displacement(value: int, size: int) -> bytes:
    """Displacements are signed, including branch offsets."""
    if size == 0:
        return b""
    if size not in (1, 4):
        raise EncoderError(f"invalid displacement size: {size}")
    try:
        return value.to_bytes(size, "little", signed=True)
    except OverflowError:
        raise EncoderError(f"displacement {value} does not fit in {size * 8} bits") from None


def encode_immediate(value: int, size: int) -> bytes:
    if size not in (1, 2, 4, 8):
        raise EncoderError(f"invalid immediate size: {size}")
    mask = (1 << (size * 8)) - 1
    return (value & mask).to_bytes(size, "little")


def _set_prefixes(
    result: EncodedInstruction,
    bits: int,
    *,
    reg: str | None = None,
    base: str | None = None,
    index: str | None = None,
    address_32: bool = False,
) -> None:
    """Use the register in each actual field, including opcode-embedded registers."""
    result.legacy_prefix = encode_legacy_prefix(
        operand_size_override=bits == 16, address_size_override=address_32,
    )
    result.rex = encode_rex(
        w=bits == 64, r=_is_extended(reg), x=_is_extended(index), b=_is_extended(base),
    )
    if not result.rex and (reg in _LOW_REX or base in _LOW_REX):
        result.rex = b"\x40"
    if result.rex and (reg in _HIGH_BYTE or base in _HIGH_BYTE):
        raise EncoderError("high byte registers cannot be encoded with a REX prefix")


def _encode_memory(
    result: EncodedInstruction, mem: Operand, reg_field: int,
    bits: int, reg: str | None,
) -> None:
    base, index, scale, disp = mem.base, mem.index, mem.scale, mem.disp

    # An index field of 4 without REX.X means "no index". An unscaled
    # stack pointer can occupy the base field instead.
    if index in ("ESP", "RSP"):
        if scale != 1 or base in ("ESP", "RSP"):
            raise EncoderError("stack pointer cannot be encoded as a SIB index")
        base, index = index, base

    if base == "RIP":
        _set_prefixes(result, bits, reg=reg)
        result.modrm = encode_modrm(0, reg_field, 5)
        result.displacement = encode_displacement(disp, 4)
        return

    address_32 = base in REG32 or index in REG32
    if base is None and index is None and 0x80000000 <= disp <= 0xFFFFFFFF:
        # Avoid sign-extending an absolute address in the upper half of 4 GiB.
        address_32 = True
    if address_32 and 0x80000000 <= disp <= 0xFFFFFFFF:
        disp -= 1 << 32
    _set_prefixes(result, bits, reg=reg, base=base, index=index, address_32=address_32)

    # Both an absolute disp32 and an index with no base require a SIB
    # with base=5. ModR/M r/m=5 alone would address relative to RIP.
    base_field = 5 if base is None else _reg_enc(base)
    if base is None:
        mod, disp_size = 0, 4
    elif disp == 0 and base_field != 5:
        mod, disp_size = 0, 0
    elif -128 <= disp <= 127:
        mod, disp_size = 1, 1
    else:
        mod, disp_size = 2, 4

    rm = base_field
    if base is None or index is not None or base_field == 4:
        rm = 4
        index_field = 4 if index is None else _reg_enc(index)
        result.sib = encode_sib(scale, index_field, base_field)
    result.modrm = encode_modrm(mod, reg_field, rm)
    result.displacement = encode_displacement(disp, disp_size)


def _encode_rm(
    opcode: int, bits: int, reg: str | int, rm: Operand, immediate: bytes = b"",
) -> bytes:
    """Encode a ModR/M instruction. An integer reg selects an opcode extension."""
    result = EncodedInstruction()
    # All supported ModR/M opcode pairs select the byte operation with bit 0 clear.
    if bits == 8:
        opcode &= 0xFE
    result.opcode = bytes([opcode])
    result.immediate = immediate
    if isinstance(reg, str):
        register, reg_field = reg, _reg_enc(reg)
    else:
        register, reg_field = None, reg
    if rm.op_type == OperandType.MEMORY:
        _encode_memory(result, rm, reg_field, bits, register)
    else:
        base = rm.value.upper()
        _set_prefixes(result, bits, reg=register, base=base)
        result.modrm = encode_modrm(3, reg_field, _reg_enc(base))
    return result.to_bytes()


def _opcode_register(opcode: int, reg: str, bits: int, immediate: bytes = b"") -> bytes:
    result = EncodedInstruction()
    _set_prefixes(result, bits, base=reg)
    result.opcode = bytes([opcode + _reg_enc(reg)])
    result.immediate = immediate
    return result.to_bytes()


# For binary operations bit 1 selects the direction of a memory transfer.
_ALU = {
    #       r/m, reg   immediate extension
    "ADD": (0x01, 0), "OR":  (0x09, 1), "AND": (0x21, 4),
    "SUB": (0x29, 5), "XOR": (0x31, 6), "CMP": (0x39, 7),
}

_UNARY = {
    "INC": (0xFF, 0), "DEC":  (0xFF, 1),
    "NOT": (0xF7, 2), "NEG":  (0xF7, 3),
    "MUL": (0xF7, 4), "IMUL": (0xF7, 5),
    "DIV": (0xF7, 6), "IDIV": (0xF7, 7),
}

_SHIFT = {"ROL": 0, "ROR": 1, "RCL": 2, "RCR": 3, "SHL": 4, "SHR": 5, "SAR": 7}
_SIMPLE = {"NOP": b"\x90", "RET": b"\xc3", "HLT": b"\xf4", "SYSCALL": b"\x0f\x05"}
_JCC = {
    "JO": 0x80, "JNO": 0x81, "JB": 0x82, "JNB": 0x83,
    "JE": 0x84, "JZ":  0x84, "JNE": 0x85, "JNZ": 0x85,
    "JBE": 0x86, "JA": 0x87, "JS": 0x88, "JNS": 0x89,
    "JP": 0x8A, "JNP": 0x8B, "JL": 0x8C, "JGE": 0x8D,
    "JLE": 0x8E, "JG": 0x8F,
}
_LOOP = {"LOOP": 0xE2, "LOOPE": 0xE1, "LOOPNE": 0xE0}
_NEAR = {"JMP": b"\xe9", "CALL": b"\xe8"}


def _register_bits(name: str) -> int:
    if name not in ALLREGS:
        raise EncoderError(f"unknown register '{name}'")
    return REGISTER_SIZE[name]


def _unsupported(instr: IRInstructions) -> EncoderError:
    operands = ", ".join(op.op_type for op in instr.operands) or "no operands"
    return EncoderError(f"{instr.mnemonic}: unsupported operand combination ({operands})")


def _label_value(operand: Operand, sizing: bool) -> int:
    if sizing:
        return 0
    if operand.resolved_offset is None:
        raise EncoderError(f"unresolved label: {operand.value}")
    return operand.resolved_offset


def _encode_binary(instr: IRInstructions, sizing: bool) -> bytes:
    if len(instr.operands) != 2:
        raise _unsupported(instr)
    dst, src = instr.operands
    mov = instr.mnemonic == "MOV"
    opcode, digit = (0x89, 0) if mov else _ALU[instr.mnemonic]

    if dst.op_type == OperandType.REGISTER:
        reg = dst.value.upper()
        bits = _register_bits(reg)
        if src.op_type == OperandType.REGISTER:
            return _encode_rm(opcode, bits, src.value.upper(), dst)
        if src.op_type == OperandType.MEMORY:
            return _encode_rm(opcode + 2, bits, reg, src)
        if mov and src.op_type in (OperandType.IMMEDIATE, OperandType.LABEL_REF):
            value = src.value if src.op_type == OperandType.IMMEDIATE else _label_value(src, sizing)
            return _opcode_register(
                0xB0 if bits == 8 else 0xB8, reg, bits, encode_immediate(value, bits // 8),
            )
        if src.op_type == OperandType.IMMEDIATE:
            # 83 /digit sign-extends its byte. A positive 128..255 needs
            # the full immediate when the destination is wider than a byte.
            if bits == 8:
                opcode, size = 0x80, 1
            elif -128 <= src.value <= 127:
                opcode, size = 0x83, 1
            else:
                opcode, size = 0x81, 2 if bits == 16 else 4
            return _encode_rm(opcode, bits, digit, dst, encode_immediate(src.value, size))

    if dst.op_type == OperandType.MEMORY:
        if src.op_type == OperandType.REGISTER:
            reg = src.value.upper()
            bits = _register_bits(reg)
            return _encode_rm(opcode, bits, reg, dst)
        if mov and src.op_type == OperandType.IMMEDIATE:
            bits = dst.size
            if bits == OperandSize.NONE:
                raise EncoderError("MOV memory immediate requires a size hint")
            size = min(bits // 8, 4)
            return _encode_rm(0xC7, bits, 0, dst, encode_immediate(src.value, size))
    raise _unsupported(instr)


def _encode_shift(instr: IRInstructions) -> bytes:
    ops = instr.operands
    if len(ops) not in (1, 2) or ops[0].op_type != OperandType.REGISTER:
        raise _unsupported(instr)
    bits = _register_bits(ops[0].value.upper())
    count = ops[1] if len(ops) == 2 else None
    immediate = b""
    if count is None or (count.op_type == OperandType.IMMEDIATE and count.value == 1):
        opcode = 0xD1
    elif count.op_type == OperandType.IMMEDIATE:
        opcode = 0xC1
        immediate = encode_immediate(count.value, 1)
    elif count.op_type == OperandType.REGISTER and count.value.upper() == "CL":
        opcode = 0xD3
    else:
        raise _unsupported(instr)
    return _encode_rm(opcode, bits, _SHIFT[instr.mnemonic], ops[0], immediate)


def _encode_branch(instr: IRInstructions, offset: int | None) -> bytes:
    mnemonic = instr.mnemonic
    op = instr.operands[0]
    if mnemonic in _NEAR and op.op_type == OperandType.REGISTER:
        # Indirect CALL/JMP default to 64 bits and do not require REX.W.
        return _encode_rm(0xFF, 0, 2 if mnemonic == "CALL" else 4, op)
    if op.op_type != OperandType.LABEL_REF:
        raise _unsupported(instr)

    size = 4
    if mnemonic in _LOOP:
        opcode = bytes([_LOOP[mnemonic]])
        size = 1
    elif mnemonic in _JCC:
        opcode = bytes([0x0F, _JCC[mnemonic]])
    else:
        opcode = _NEAR[mnemonic]

    if offset is None:
        return opcode + bytes(size)
    relative = _label_value(op, sizing=False) - (offset + len(opcode) + size)
    if size == 1 and not -128 <= relative <= 127:
        raise EncoderError(f"{mnemonic} target out of short range: {relative}")
    return opcode + encode_displacement(relative, size)


def _encode_instruction(instr: IRInstructions, offset: int | None) -> bytes | None:
    """Use fixed-width placeholders for unresolved fields when offset is None."""
    name, ops = instr.mnemonic, instr.operands
    if name in _SIMPLE:
        if ops:
            raise _unsupported(instr)
        return _SIMPLE[name]
    if name == "MOV" or name in _ALU:
        return _encode_binary(instr, sizing=offset is None)
    if name in _SHIFT:
        return _encode_shift(instr)

    if name in _NEAR or name in _JCC or name in _LOOP:
        if len(ops) != 1:
            raise _unsupported(instr)
        return _encode_branch(instr, offset)

    if name not in _UNARY and name not in ("PUSH", "POP", "INT"):
        # Some mnemonics are recognized by the front end only.
        return None
    if len(ops) != 1:
        raise _unsupported(instr)
    op = ops[0]
    if name == "INT":
        if op.op_type != OperandType.IMMEDIATE:
            raise _unsupported(instr)
        return b"\xcd" + encode_immediate(op.value, 1)

    if name == "PUSH" and op.op_type == OperandType.IMMEDIATE:
        if -128 <= op.value <= 127:
            return b"\x6a" + encode_immediate(op.value, 1)
        return b"\x68" + encode_immediate(op.value, 4)

    if op.op_type != OperandType.REGISTER:
        raise _unsupported(instr)
    reg = op.value.upper()
    bits = _register_bits(reg)
    if name in ("PUSH", "POP"):
        # Stack operations default to 64 bits, like indirect branches.
        return _opcode_register(0x50 if name == "PUSH" else 0x58, reg, 16 if bits == 16 else 0)
    opcode, digit = _UNARY[name]
    return _encode_rm(opcode, bits, digit, op)


def _encode_at(instr: IRInstructions, offset: int | None) -> bytes | None:
    try:
        return _encode_instruction(instr, offset)
    except EncoderError as error:
        raise EncoderError(str(error), instr.line, instr.column) from error


def instruction_size(instr: IRInstructions) -> int | None:
    """Return the exact encoded size, or None for front-end-only mnemonics."""
    encoded = _encode_at(instr, None)
    return None if encoded is None else len(encoded)


def _encode_data(node: IRData) -> bytes:
    unit = node.size // 8
    if node.is_reserve:
        return bytes(unit * sum(node.values))
    return b"".join(
        value.encode("utf-8") if isinstance(value, str) else encode_immediate(value, unit)
        for value in node.values
    )


class Encoder:
    def __init__(self, program: IRProgram, sym_table: SymbolTable):
        self.program = program
        self.sym_table = sym_table
        self.output = b""
        self.offset = sym_table.base_address

    def encode(self) -> bytes:
        """Emit a fresh binary for every call, using the resolved base address."""
        self.offset = self.sym_table.base_address
        self.output = b""
        output = bytearray()
        for node in self.program.nodes:
            if isinstance(node, IRInstructions):
                encoded = _encode_at(node, self.offset)
                if encoded is None:
                    raise EncoderError(
                        f"unsupported mnemonic: '{node.mnemonic}'", node.line, node.column,
                    )
                node.enc_bytes = encoded
            elif isinstance(node, IRData):
                encoded = _encode_data(node)
            else:
                continue
            output.extend(encoded)
            self.offset += len(encoded)

        self.output = bytes(output)
        return self.output
