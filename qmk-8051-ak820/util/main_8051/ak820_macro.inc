; @module ak820_macro.asm
; @before 75394dde051a15eb4a4b16db59de2ed4f7ac10f0202ce57395db09a5e23de2a4
; @after 88a6dcfb5975d5d094713dc1406efc07a9a89a3cf0b3d9684369c8ee49fb40de
; @replace 320 8
	movx	a,@dptr
	cjne	a,#0x01,00190$
00190$:
	mov  _parse_byte_sloc0_1_0,c
_ak820_exit_008 = .
	ret
00102$:
;	keyboards/ajazz/ak820/ak820_macro.c:55: if (pending_parse.arguments == 3) {
	mov	dptr,#(_pending_parse + 0x0001)
; @replace 335 10
	mov	r4,a
	dec	r4
	cjne	r4,#0x07,00193$
00193$:
	jnc	_ak820_exit_008
; Reuse nearby return.
00104$:
;	keyboards/ajazz/ak820/ak820_macro.c:57: pending_parse.arguments = value <= 3 ? 1 : 2;
	mov	a,r5
	add	a,#0xff - 0x03
; @replace 394 14
;	keyboards/ajazz/ak820/ak820_macro.c:65: } else if (value >= 128) {
	cjne	r6,#0x80,00201$
00201$:
;	keyboards/ajazz/ak820/ak820_macro.c:68: return false;
	jnc	_ak820_exit_009
; Reuse nearby return.
00120$:
;	keyboards/ajazz/ak820/ak820_macro.c:70: return true;
	setb	c
;	keyboards/ajazz/ak820/ak820_macro.c:71: }
_ak820_exit_009 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'matches'
;------------------------------------------------------------
; @replace 843 10
	pop	ar6
	pop	ar7
	pop	ar3
	pop	ar2
	jnc	_ak820_exit_007
; Reuse nearby return.
00153$:
	inc	r0
;	keyboards/ajazz/ak820/ak820_macro.c:139: while (i--) if (!parse_byte(*data++)) return false;
	cjne	r0,#0x00,00152$
; @replace 882 8
	pop	ar5
	pop	ar6
	pop	ar7
	jc	00136$
_ak820_exit_007 = .
	ret
00138$:
;	keyboards/ajazz/ak820/ak820_macro.c:140: complete = pending_parse.terminated == DYNAMIC_KEYMAP_MACRO_COUNT;
	mov	dptr,#_pending_parse
