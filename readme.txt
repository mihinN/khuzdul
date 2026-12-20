Khuzdul 
/* koozdul */ 

khuzdul is a x86_64 custom, educational, strictly two-pass x86-64 assembler written entirely in Python. 
It translates x86-64 assembly source code directly into raw, flat machine-code binaries (`.bin`). 

Unlike standard assemblers (like NASM or GAS) that prioritize complex object file generation (ELF/PE),
"Khuz" is designed with a strong focus on security research, reverse engineering, and shellcode development. 
Its Intermediate Representation (IR) layer includes built-in constructs for shellcode constraints, 
such as badchar filtering and position-independent code (PIC) verification.

in parser using simple grammar like Recursive Descent LL1 parsing.
currently this generates raw binaries only and hope to add ELF, PE in future.
adding extra complexity (IR and symbol layer) for shellcode engine. easy to optimize with that. 

this project still in alpha stage an dong development in future with free time.
and these are the limitations: 
- no JMP shortneing (check this:)
- no Floating point Operations 
- no Math expressions 
- no Sementic Validations

add these on next stages. 

* **Raw Flat Binary Output:** Perfect for testing shellcode, writing bootloaders, or executing raw memory payloads.
* **x86-64 Instruction Support:** Handles a wide array of General Purpose, Control Flow, SIMD (SSE/AVX), and Bit Manipulation instructions.
* **Complex Memory Operands:** Fully supports SIB (Scale-Index-Base) addressing forms (e.g., `[EBX + ECX*4 + 8]`) and `RIP`-relative addressing.
* **Data Directives:** Supports `DB`, `DW`, `DD`, `DQ`, and buffer reservation (`RESB`, `RESW`, etc.).
* **Shellcode Constraints (IR Layer):** Infrastructure to eventually enforce `BADCHARS`, size limits, and `AVOID_NULL` encoding preferences natively.


still there is no creative , already added tested theories , parsing and lexing techniques. just build a pipeline 
to get raw binaries out of x86 assembly instructions.


[0 - INTRODUCTION:]

Khuzdul is an educational, two-pass x86-64 assembler written in pure Python. 
It translates x86-64 assembly source into raw flat machine-code binaries 
(.bin)no ELF, no PE, just bytes. mainstream assemblers like NASM and GAS focus 
on producing object files for the system linker, Khuzdul is built for 
security research, reverse engineering, and shellcode development. 

currently the IR layer carries shellcode-aware metadata (bad-character filtering, 
PIC verification, encoding preferences) as first-class concerns rather than 
afterthoughts.

still there is nothing special fancy thing happend inside here. i newly research 
parser , lexer or optimize IR layer. In parser we use LL1 Recursive Descent Parsing 
technique. in future i hope research more in shellcode engine.

This project is still on Alpha stage an doing Development in future with Free time. 
currently these are the Limitations: 
- no JMP shortneing (check this:)
- no Floating point Operations 
- no Math expressions 
- no Sementic Validations

[1 - FEATURES:]
- Raw flat binary output
- Broad x86-64 ISA coverage
- Full SIB addressing 
- RIP-relative addressing
- Data directives
- Shellcode constraint scaffolding : BADCHARS, MAX_SIZE, and AVOID_NULL

[2 - Architecture:]
Using typical assembler development architecture. nothing new! 
source.asm -> Lexer -> Parser -> IR  -> SymbolTable -> Encoder ->  out.binaries
- Lexer :  character-by-character scanner. No regex.
- Parser : recursive-descent (LL(1)). 
- IR : instructions, labels, directives, data, plus shellcode constraints attached to 
       the program.
- Symbol table : Two passes 
                 01 : walks the IR sizing every instruction
                 02 : recording label offsets; pass 2 resolves every LABEL_REF operand.
- Encoder - emits prefixes, REX, opcode, ModR/M, SIB, displacement, and immediate.

[3 - RUN:]
python -m assembler hello.asm -o hello.bin
Requirements : Python3 , Pytest 
[04 - Limitations:]
- No jump shortening
- No floating-point instructions
- No expression evaluator
- No semantic validation beyond syntax.
- NO ELF , NO PE , NO COFF , NO XCOFF 

[4 - TODO:]
- Branch-displacement optimization (jump shortening).
- Expression evaluator for immediates.
- Semantic validation pass — operand-size compatibility, register-class checks.
- ELF and PE output.
- Wire shellcode constraints
- Floating-point support.

[5 - ACK: ]
Built as a learning project.The pipeline (lex → parse → IR → resolve → encode) is textbook. 
the design decisions inside each stage are mine.






── = EOF ] 


Khuzdul 
/* koozdul */ 

khuzdul is a x86_64 custom, educational, strictly two-pass x86-64 assembler written 
entirely in Python (i know performance wise that was not a great idea , but here i need 
just learn x86 encoding and as quickly build get flat binry output). It translates x86-64 assembly source code directly into raw, flat machine-code binaries (`.bin`). 

Unlike standard assemblers (like NASM or GAS) that prioritize complex object file generation (ELF/PE),
"Khuz" is designed with a strong focus on security research, reverse engineering, and shellcode development. 
Its Intermediate Representation (IR) layer includes built-in constructs for shellcode constraints, 
such as badchar filtering and position-independent code (PIC) verification.

in parser using simple grammar like Recursive Descent LL1 parsing.
currently this generates raw binaries only and hope to add ELF, PE in future.
adding extra complexity (IR and symbol layer) for shellcode engine. easy to optimize with that. 

this project still in alpha stage an dong development in future with free time.
and these are the limitations: 
- no JMP shortneing (check this:)
- no Floating point Operations 
- no Math expressions 
- no Sementic Validations

