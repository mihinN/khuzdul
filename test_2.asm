; Input:
;   rsi = pointer to array
;   rcx = number of elements
;
; Output:
;   rax = sum

    xor rax, rax        ; sum = 0

loop:
    add rax, [rsi]      ; sum += current number
    add rsi, 8          ; move to next 64-bit number
    dec rcx             ; count--
    jnz loop            ; continue while count != 0

    ; rax contains the sum
