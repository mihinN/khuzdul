import subprocess
import sys
from pathlib import Path

import pytest

from assembler.cli import main


ROOT = Path(__file__).resolve().parents[1]


def test_module_runs_readme_example(tmp_path):
    source = tmp_path / "hello.asm"
    source.write_text(
        "_start:\n    xor rax, rax\n    xor rdi, rdi\n    inc rax\n    ret\n",
        encoding="utf-8",
    )
    output = tmp_path / "hello.bin"
    result = subprocess.run(
        [sys.executable, "-m", "assembler", source, "-o", output],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert output.read_bytes() == bytes.fromhex("48 31 c0 48 31 ff 48 ff c0 c3")


def test_legacy_script_preserves_options_and_default_output(tmp_path):
    source = tmp_path / "sample.asm"
    source.write_text("start:\n    nop\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, ROOT / "khuz.py", source, "-b", "0x1000", "--dump-ir", "--dump-sym"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "out.bin").read_bytes() == b"\x90"
    assert "NOP" in result.stdout
    assert "START" in result.stdout
    assert "0x00001000" in result.stdout


@pytest.mark.parametrize(("sample", "length", "tail"), [
    ("test.asm", 37, "0f 05"),
    ("test_2.asm", 19, "0f 85 f0 ff ff ff"),
    ("test/samples/mov_reg32.asm", 10, "89 c3 89 d8 89 d1 89 ec 89 f7"),
    ("new_boot.asm", 512, "55 aa"),
])
def test_sample_binary_layout(tmp_path, sample, length, tail):
    output = tmp_path / "sample.bin"
    assert main([str(ROOT / sample), "-o", str(output)]) == 0
    code = output.read_bytes()
    assert len(code) == length
    assert code.endswith(bytes.fromhex(tail))


@pytest.mark.parametrize("line", ["@", "mov eax,", "jmp missing", "fakeinstr eax"])
def test_assembly_error_preserves_output(tmp_path, capsys, line):
    source = tmp_path / "bad.asm"
    source.write_text(f"nop\n{line}\n", encoding="utf-8")
    output = tmp_path / "existing.bin"
    output.write_bytes(b"original")

    assert main([str(source), "--output", str(output)]) == 1
    assert "Assembly Failed" in capsys.readouterr().err
    assert output.read_bytes() == b"original"


def test_missing_input_creates_no_output(tmp_path):
    output = tmp_path / "output.bin"
    result = subprocess.run(
        [sys.executable, "-m", "assembler", tmp_path / "missing.asm", "-o", output],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "missing.asm" in result.stderr
    assert "Traceback" not in result.stderr
    assert not output.exists()
