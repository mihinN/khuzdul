"""Command-line interface for the Khuzdul assembler."""

import argparse
import sys
from pathlib import Path

from .encoder import Encoder
from .error import AssemblerError
from .lexer import Lexer
from .parser import Parser
from .symbol_table import SymbolTable


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Khuzdul x86-64 assembler")
    parser.add_argument("input", type=Path, help="Input assembly source file")
    parser.add_argument(
        "-o", "--output", type=Path, default=Path("out.bin"),
        help="Output raw binary file (default: out.bin)",
    )
    parser.add_argument(
        "-b", "--base", type=lambda value: int(value, 0), default=0,
        help="Base address/ORG (e.g., 0x400000). Default: 0.",
    )
    parser.add_argument("--dump-ir", action="store_true", help="Print the intermediate representation")
    parser.add_argument("--dump-sym", action="store_true", help="Print the resolved symbol table")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"Error: Could not find input file '{args.input}'", file=sys.stderr)
        return 1

    try:
        source = args.input.read_text(encoding="utf-8")
        print(f"[*] Assembling '{args.input}'...")
        program = Parser(Lexer(source).tokenize()).parse()
        if args.dump_ir:
            program.dump()

        symbols = SymbolTable(base_address=args.base)
        symbols.build(program)
        if args.dump_sym:
            symbols.dump()

        machine_code = Encoder(program, symbols).encode()
        args.output.write_bytes(machine_code)
    except AssemblerError as error:
        print(f"[-] Assembly Failed:\n{error}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"[+] Success! Wrote {len(machine_code)} bytes to '{args.output}'")
    return 0
