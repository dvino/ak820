; @module ak820_vial_actions.asm
; @before 05fcfe58a7df6b0a786131e86bc18bbc72b5d6357c7c7d5bdf2aef9704e1513c
; @after 407e84902f6d4471dc9eec12962546f5a34bb055a3dde74d9b8787eef3fa484a
; @replace 30 95
	setb c
00106$:
	ret
00105$:
; Group 52 has four existing actions and OSL. Keep the low layers 0..5
; for each. Check the original four groups first. In the fallback, ADD
; maps 80..85 to 0..5 with carry set, then SUBB tests against 5 + carry.
	cjne a,#50,00110$
	mov a,dpl
	anl a,#158
	subb a,#6
	jc 00106$
	mov a,dpl
	anl a,#0xbf
	add a,#0x80
	subb a,#5
	jc 00106$
	mov a,dpl
	anl a,#0xef
	add a,#-176
	add a,#15
	jc 00106$
	mov a,dpl
	add a,#-230
	add a,#6
	ret
00110$:
	cjne a,#88,00112$
	mov a,dpl
	add a,#-46
	add a,#14
	jc 00106$
	add a,#25
	add a,#7
	ret
00112$:
	cjne a,#87,00113$
	mov a,dpl
	subb a,#16
	ret
00113$:
	cjne a,#80,00114$
	mov a,dpl
	subb a,#30
	jc 00180$
	add a,#-2
	subb a,#2
00180$:
	ret
00114$:
	cjne a,#48,00111$
	mov a,dpl
	subb a,#192
	ret
00111$:
	cjne a,#92,00115$
	mov a,dpl
	add a,#-89
	add a,#9
	jc 00106$
	add a,#-44
	add a,#5
	jc 00106$
	add a,#3
	add a,#4
	jc 00106$
	add a,#16
	add a,#6
	jc 00106$
	mov a,dpl
	anl a,#0xf7
	add a,#-23
	add a,#7
	ret
00115$:
	cjne a,#94,00116$
	mov a,dpl
	subb a,#3
	ret
00116$:
	clr c
	ret
; DPTR = ten-byte XDATA row. Uses A, R5 and DPTR. Return validity in carry.
	.globl _ak820_key_override_valid
; function ak820_key_override_valid
_ak820_key_override_valid:
; Trigger 0 is an editable blank row. Other triggers are 04..C2 or CD..DF.
; The empty right-hand modifier prefix is only legal with ordinary keys.
	movx	a,@dptr
	jz	00101$
	add	a,#-4
	add	a,#-191
	jnc	00101$
	add	a,#-10
	add	a,#-19
	jc	00102$
00101$:
	inc	dptr
	movx	a,@dptr
	jnz	00102$
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	inc	dptr
	movx	a,@dptr
	add	a,#-32
	jc	00102$
	xch	a,r5
; Two additions put the ordinary range 04..A4 in carry and leave
; (key - 4) modulo 256 in A. Check the prefix first on the other paths.
	add	a,#-165
	add	a,#161
	jc	00104$
	cjne	r5,#0xf0,00103$
00102$:
	clr	c
	ret
00103$:
	add	a,#4
	jz	00104$
	add	a,#-165
	add	a,#-30
	jnc	00104$
	add	a,#-10
	add	a,#-27
	jc	00102$
00104$:
; Row offset 3 to options at offset 9, including 256-byte page crossings.
	mov	a,dpl
	add	a,#6
	mov	dpl,a
	jnc	00106$
	inc	dph
00106$:
	movx a,@dptr
	mov c,acc.6
	cpl c
	ret
