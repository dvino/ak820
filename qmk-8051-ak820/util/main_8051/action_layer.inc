; @module quantum/action_layer.asm
; @before e767010e8f5cc5554dad4ca7bf897a92c001c3417801da70eb9925492c28f063
; @after 8663d591a1d5291f5063b01b8a44c0363d2ba1503c8924d90d1408ff4ef8405f
; @replace 660 23
;	quantum/action_layer.c:19: static uint16_t ak820_magic_key(uint16_t code) __naked {
;	-----------------------------------------
;	 function ak820_magic_key
;	-----------------------------------------
	.globl _ak820_ec_swap
_ak820_magic_key:
;	naked function: no prologue.
;	quantum/action_layer.c:70: __endasm;
	mov a,dph
	mov r7,a
	add a,#-80
	jc 00009$
	mov r6,dpl
	mov dptr,#_keymap_config
	movx a,@dptr
	mov dph,r7
	mov dpl,r6
	anl a,#0x63
	jz 00010$
	mov b,a
	anl a,#3
	jz 00005$
	mov a,dpl
; @replace 689 30
	ret
00004$:
	jnb b.0,00005$
	cjne a,#0xe0,00005$
00013$:
	mov dpl,#0x39
	ret
00005$:
	mov a,dpl
	jnb b.5,00007$
	cjne a,#0x35,00006$
00014$:
	mov dpl,#0x29
	ret
00006$:
	cjne a,#0x29,00007$
	mov dpl,#0x35
	ret
00007$:
	jnb b.6,00010$
	cjne a,#0x31,00008$
	mov dpl,#0x2a
	ret
00008$:
	cjne a,#0x2a,00010$
	mov dpl,#0x31
00009$:
	ret
00010$:
	jnb _ak820_ec_swap,00009$
	mov a,dpl
	cjne a,#0x29,00011$
	sjmp 00013$
00011$:
	cjne a,#0x39,00012$
	sjmp 00014$
00012$:
	cjne a,#0x82,00009$
	sjmp 00014$
;	quantum/action_layer.c:71: }
;	naked function: no epilogue.
;------------------------------------------------------------
;Allocation info for local variables in function 'KEYCODE2SYSTEM'
; @replace 811 69
	movx	a,@dptr
	orl	ar7,a
	mov	dptr,#_ak820_locked
	movx	a,@dptr
; Combine the six held-layer references with the already computed state.
; 0113 loads DPTR from R5 and A. R7 is live across tri_layer_derived only.
	orl	ar7,a
	mov	r5,#_layer_refs
	mov	a,#(_layer_refs >> 8)
	lcall	_ak820_outline_0113
	mov	r5,#6
	mov	r6,#1
00931$:
	movx	a,@dptr
	jz	00932$
	mov	a,r6
	orl	ar7,a
00932$:
	inc	dptr
	mov	a,r6
	add	a,acc
	mov	r6,a
	djnz	r5,00931$
	mov	dptr,#_default_layer_state
	movx	a,@dptr
	orl	a,r7
	mov	dpl,a
	push	ar7
	lcall	_ak820_tri_layer_derived
	pop	ar7
	mov	a,dpl
	orl	a,r7
	mov	dpl,a
	lcall	_layer_state_set_kb
	mov	a,dpl
	mov	dptr,#_layer_state
	movx	@dptr,a
; An MO/TO/OSL or default-layer change need not send a keyboard report.
; Schedule the foreground projector while a captured source could change.
	mov	dptr,#_ak820_override_source
	movx	a,@dptr
	inc	a
	jz	00933$
	setb	_ak820_override_report_due
00933$:
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'layer_hold_on'
;------------------------------------------------------------
; @replace 1412 4
	.globl _ak820_outline_0167
	.globl _ak820_outline_0174
	.globl _ak820_outline_0191
	.globl _ak820_outline_0209
	.globl _ak820_override_source
	.globl _ak820_override_report_due
