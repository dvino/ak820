; @module ak820_dynamic_macro.asm
; @before c19f537ae2edba1ab739e825651e7ab82de4343a807860dce6b0a40d1dd9ead9
; @after c2f2ebdc6adce88b405835d0e19c22f48d51a9df11f9eb014b828b3dd2dc16a2
; @replace 882 10
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:185: __endasm;
	mov b,dpl
	mov dptr,#_dm_open
	movx a,@dptr
	jz	_ak820_exit_004
; Reuse nearby return.
00001$:
	push ar0
	push ar1
	push ar2
; @replace 970 8
	pop ar3
	pop ar2
	pop ar1
	pop ar0
_ak820_exit_004 = .
	ret
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:186: }
;	naked function: no epilogue.
;------------------------------------------------------------
; @replace 985 19
;	naked function: no prologue.
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:329: __endasm;
	mov dptr,#_dm_record
	movx a,@dptr
	jz	_ak820_exit_004
; Reuse nearby return.
00001$:
	dec a
	mov b,a
	clr a
	movx @dptr,a
	mov dptr,#_dm_open
	movx a,@dptr
	jz	_ak820_exit_004
; Reuse nearby return.
00002$:
	push ar0
	push ar1
	push ar2
; @replace 1345 8
	add	a,#0xff - 0xa4
	jnc	00102$
;	free result
00101$:
_ak820_exit_005 = .
	ret
00102$:
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:414: if (!pressed) { dm_release(code); return; }
	mov	dptr,#_ak820_dynamic_macro_observe_PARM_2
; @replace 1382 10
	subb	a,#0xff
	mov	a,r5
	xrl	a,#0x80
	subb	a,#0x80
	jnc	_ak820_exit_005
; Reuse nearby return.
00109$:
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:417: uint8_t pos = DM_POS(slot, count);
	mov	a,r7
	jz	00115$
; @replace 1543 11
	mov	a,r7
	cjne	a,ar6,00107$
	.globl _ak820_tailshare_00002
_ak820_tailshare_00002 = .
_ak820_exit_003 = .
	mov	dptr,#_dm_play
	clr	a
	movx	@dptr,a
_ak820_exit_006 = .
	ret
00107$:
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:437: if (dm_play > 2) {
	mov	dptr,#_dm_play
; @replace 1558 20
;	free result
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:438: if (ak820_print_blocked()) { dm_play = 0; return; }
	lcall	_ak820_print_blocked
	mov	a, dpl
	jnz	_ak820_exit_003
; Reuse nearby direct.
00109$:
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:440: if (!ak820_usb_digit_ready(keymap_config.nkro)) return;
	mov	dptr,#_keymap_config
	movx	a,@dptr
	rl	a
	anl	a,#0x01
	mov	dpl,a
	lcall	_ak820_usb_digit_ready
	jnc	_ak820_exit_006
; Reuse nearby return.
00111$:
;	keyboards/ajazz/ak820/ak820_dynamic_macro.c:446: code = dm_digits[dm_index++];
	mov	dptr,#_dm_index
	movx	a,@dptr
