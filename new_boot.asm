bits 16
org 0x7C00

_start:
    mov ah, 0x0E    
    mov al, 0x48    
    int 0x10        
    
    mov al, 0x69    
    int 0x10
    
    mov al, 0x21    
    int 0x10

.hang:
    hlt             
    jmp .hang       

; The fixed near jump brings the code to 20 bytes. Put the signature at 510.
resb 490
dw 0xAA55
