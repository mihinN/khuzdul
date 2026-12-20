# assembler/symbol_table.py
#
# two-pass symbol resolution
#   pass 1 :  walk nodes, accumulate offset, record label -> offset
#   pass 2 :  walk instructions, resolve every LABEL_REF operand
#
# size estimation in pass 1 uses the same logic the encoder will use, so
# offsets agree.  no jump-shortening — we always assume the long form
# (rel32) for jumps/calls and rel8 for LOOP/LOOPNE/LOOPE.
#
# all label names are normalised to UPPER CASE.  the parser already
# uppercases LABEL_REF values; we uppercase IRLabel.name on insertion.

from assembler.encoder import instruction_size
from assembler.error import SymbolError
from assembler.ir import (
    IRData, IRDirectives, IRInstructions, IRLabel,
    OperandType,
)


# **** Errors ****

class DuplicateLabelError(SymbolError):
    """raised when the same label is defined twice"""
    pass


class UndefinedLabelError(SymbolError):
    """raised when a LABEL_REF cannot be resolved"""
    pass


# **** Symbol record ****

class Symbol:
    def __init__(
        self,
        name: str,
        offset: int = 0,
        is_global: bool = False,
        is_extern: bool = False,
        is_local: bool = False,
        line: int = 0,
    ):
        self.name      = name
        self.offset    = offset
        self.is_global = is_global
        self.is_extern = is_extern
        self.is_local  = is_local
        self.line      = line

    def __repr__(self):
        return f"Symbol({self.name!r}, offset=0x{self.offset:04X})"


# Some mnemonics are recognized by the parser but cannot be encoded yet.
# Keep their historical estimates for callers that only inspect the symbol
# table. The encoder still rejects them when producing a binary.
_SYMBOL_ONLY_SIZES = {
    "PUSHF": 1, "POPF": 1, "PUSHFQ": 1, "POPFQ": 1,
    "CDQ": 1, "CWD": 1, "CQO": 2, "LEAVE": 1, "INT3": 1,
    "JC": 6, "JNC": 6, "JNA": 6, "JAE": 6,
}


def _estimate_instr_size(instr: IRInstructions) -> int:
    size = instruction_size(instr)
    if size is not None:
        return size

    # These unimplemented forms use the same layout as the equivalent ADD.
    ops = instr.operands
    if instr.mnemonic in {"ADC", "SBB", "TEST"} and len(ops) == 2:
        dst, src = ops[0].op_type, ops[1].op_type
        both_regs = dst == src == OperandType.REGISTER
        alu_form = (
            (dst == OperandType.REGISTER and src in (OperandType.IMMEDIATE, OperandType.MEMORY))
            or (dst == OperandType.MEMORY and src == OperandType.REGISTER)
        )
        if both_regs or (instr.mnemonic != "TEST" and alu_form):
            size = instruction_size(IRInstructions("ADD", ops))
            if size is not None:
                return size

    return _SYMBOL_ONLY_SIZES.get(instr.mnemonic, 4)


def _data_size_bytes(node: IRData) -> int:
    unit = node.size // 8
    if node.is_reserve:
        return unit * sum(node.values)
    return sum(len(v.encode("utf-8")) if isinstance(v, str) else unit for v in node.values)


# **** SymbolTable ****

class SymbolTable:
    def __init__(self, base_address: int = 0):
        self._initial_base_address = base_address
        self.base_address = base_address
        self.symbols      = {}     # name (UPPER) -> Symbol
        self.globals      = set()
        self.externs      = set()

    # **** public API ****

    def build(self, program):
        """Resolve one program, discarding any state from a prior build."""
        self.base_address = self._initial_base_address
        self.symbols.clear()
        self.globals.clear()
        self.externs.clear()
        self._pass1(program)
        self._pass2(program)

    def lookup(self, name: str) -> Symbol:
        key = name.upper()
        if key not in self.symbols:
            raise UndefinedLabelError(f"undefined label: {name}")
        return self.symbols[key]

    def offset_of(self, name: str) -> int:
        return self.lookup(name).offset

    def dump(self):
        print("=" * 60)
        print("  SYMBOL TABLE")
        print("=" * 60)
        for name, s in self.symbols.items():
            kind = []
            if s.is_global: kind.append("GLOBAL")
            if s.is_extern: kind.append("EXTERN")
            if s.is_local : kind.append("LOCAL")
            print(f"  {name:<20}  0x{s.offset:08X}  {' '.join(kind)}")
        print("=" * 60)

    # **** pass 1 ****

    def _pass1(self, program):
        """
        walk nodes in order.  for every IRLabel, register a Symbol at the
        current offset.  for every IRInstruction / IRData, advance the
        offset by the estimated size.

        also handles directives that affect the address space:
            ORG <n>           — set base_address (only valid before any code)
            GLOBAL <name>     — mark symbol global
            EXTERN <name>     — register an extern symbol at offset 0
        """
        offset = self.base_address

        for node in program.nodes:

            if isinstance(node, IRDirectives):
                name = node.name.upper()
                if name == "ORG":
                    if (
                        len(node.args) != 1
                        or not isinstance(node.args[0], int)
                        or node.args[0] < 0
                    ):
                        raise SymbolError(
                            "ORG expects one non-negative integer",
                            line=node.line, column=node.column,
                        )
                    if offset != self.base_address or any(
                        not symbol.is_extern for symbol in self.symbols.values()
                    ):
                        raise SymbolError(
                            "ORG must precede labels, instructions and data",
                            line=node.line, column=node.column,
                        )
                    self.base_address = node.args[0]
                    offset = self.base_address
                elif name == "GLOBAL":
                    for a in node.args:
                        self.globals.add(str(a).upper())
                elif name == "EXTERN":
                    for a in node.args:
                        sym_name = str(a).upper()
                        self.externs.add(sym_name)
                        if sym_name not in self.symbols:
                            self.symbols[sym_name] = Symbol(
                                name=sym_name, offset=0, is_extern=True,
                            )
                # other directives don't change the address
                continue

            if isinstance(node, IRLabel):
                key = node.name.upper()
                if key in self.symbols and not self.symbols[key].is_extern:
                    raise DuplicateLabelError(
                        f"duplicate label: {node.name}",
                        line=node.line, column=node.column,
                    )
                node.offset = offset
                self.symbols[key] = Symbol(
                    name      = key,
                    offset    = offset,
                    is_local  = node.is_local,
                    line      = node.line,
                )
                continue

            if isinstance(node, IRInstructions):
                offset += _estimate_instr_size(node)
                continue

            if isinstance(node, IRData):
                offset += _data_size_bytes(node)
                continue

        # apply globals after all labels are known
        for g in self.globals:
            if g in self.symbols:
                self.symbols[g].is_global = True

    # **** pass 2 ****

    def _pass2(self, program):
        """resolve every LABEL_REF operand to its target offset."""
        for instr in program.instructions():
            for op in instr.operands:
                if op.op_type != OperandType.LABEL_REF:
                    continue
                key = op.value.upper()
                if key not in self.symbols:
                    raise UndefinedLabelError(
                        f"undefined label: {op.value}",
                        line=instr.line, column=instr.column,
                    )
                op.resolved_offset = self.symbols[key].offset
