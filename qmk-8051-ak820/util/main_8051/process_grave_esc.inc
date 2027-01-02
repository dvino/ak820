; @module quantum/process_keycode/process_grave_esc.asm
; @before 208aa0aec53c2648a9366f933196e0714e1409466f5d0026a36842ff29a9728b
; @after cd0fa2d437853f994cbf10819fe507d90ebfb6fc044e3ddbb6b3fa7a6e646399
; @replace 611 8
	ar3 = 0x03
	ar2 = 0x02
	ar1 = 0x01
	ar0 = 0x00
; Resolve Grave Escape using the current real and weak modifiers.
; Combine the two hands and form the QSID 1 bit order (S,G,C,A).
; Return 0 for Escape or the Grave usage 35. Only presses need a choice.
; function ak820_grave_choice
_ak820_grave_choice::
	lcall _get_mods
	mov r7,dpl
	lcall _get_weak_mods
	mov a,dpl
	orl a,r7
	mov r7,a
	swap a
	orl a,r7
	mov r7,a
	anl a,#0x0a
	jz 00502$
	lcall _ak820_settings_grave_esc
	mov b,r7
	clr a
	mov c,b.1
	rlc a
	mov c,b.3
	rlc a
	mov c,b.0
	rlc a
	mov c,b.2
	rlc a
	anl a,dpl
	jnz 00501$
	mov a,#0x35
	ret
00501$:
	clr a
00502$:
	ret
;	 function process_grave_esc
;	-----------------------------------------
_process_grave_esc:
	lcall	_ak820_outline_0134
; @replace 622 68
	sjmp	00206$
00205$:
	ljmp	00119$
00206$:
	lcall _ak820_grave_choice
	mov dptr,#_process_grave_esc_shifted_30000_300
	movx @dptr,a
	mov	dptr,#_process_grave_esc_PARM_2
	lcall	_ak820_outline_0007
	jz	00116$
	mov dptr,#_process_grave_esc_shifted_30000_300
	movx a,@dptr
	jnz 00123$
	mov a,#0x29
00123$:
	mov r4,a
	mov	r5,#0x00
;	quantum/process_keycode/process_grave_esc.c:91: if (get_repeat_key_count()) {
	lcall	_get_repeat_key_count
	mov	a, dpl
; @replace 716 18
	lcall	_ak820_outline_0202
	mov	dptr,#_grave_esc_was_shifted
	movx	@dptr,a
00114$:
	mov dptr,#_process_grave_esc_shifted_30000_300
	movx a,@dptr
	jnz 00125$
	mov a,#0x29
00125$:
	mov dpl,a
	lcall	_register_code
	sjmp	00117$
00116$:
;	quantum/process_keycode/process_grave_esc.c:111: unregister_code(grave_esc_was_shifted ? KC_GRAVE : KC_ESCAPE);
