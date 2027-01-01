; Standalone C52 candidate. Input phase is 0..1999 in DPTR.
; q = phase >> 7, r = (phase & 127) + 3*q, so phase = 125*q + r.
; For 0 <= r <= 172, floor(16*r/125) = floor((131*r+9)/1024).
.module angle
.area CSEG (CODE)
_angle:
    mov a,dpl
    rlc a
    mov a,dph
    rlc a
    ; q == 0 implies DPH == 0 and DPL < 128. Skip both corrections.
    jz 00001$
    mov dph,a
    add a,dph
    add a,dph
    anl dpl,#0x7f
00001$:
    add a,dpl
    mov b,#131
    mul ab
    add a,#9
    clr a
    addc a,b
    rr a
    rr a
    anl a,#0x3f
    xch a,dph
    swap a
    add a,#192
    add a,dph
    mov dpl,a
    ret
