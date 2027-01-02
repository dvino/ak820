; @module quantum/quantum.asm
; @before b2e0c3f5b383bd18a45c8f8700174c0e70fd4133fa555894b87fc9fc61f355db
; @after dd180035fd350b608072ce73b37691d5a8e2d25d20c1f7da89e250ff20079d9b
; @replace 773 19
	mov	r5, dpl
	pop	ar6
	pop	ar7
;	quantum/quantum.c:160: if (IS_MODIFIER_KEYCODE(code) || code == KC_NO) {
	mov	a,r6
	anl	a,#0xf8
	xrl	a,#0xe0
	orl	a,r7
	jz	00101$
;	free result
00105$:
	mov	dptr,#_register_code16_code_10000_685
	lcall	_ak820_outline_0053
; @replace 837 19
	pop	ar5
	pop	ar6
	pop	ar7
;	quantum/quantum.c:181: if (IS_MODIFIER_KEYCODE(code) || code == KC_NO) {
	mov	a,r6
	anl	a,#0xf8
	xrl	a,#0xe0
	orl	a,r7
	jz	00101$
;	free result
00105$:
	mov	dptr,#_unregister_code16_code_10000_690
	lcall	_ak820_outline_0053
; @replace 1029 11
	push	ar6
	lcall	_ak820_combo_tick
	pop	ar6
	pop	ar7
	jnc	_ak820_exit_049
;	quantum/quantum.c:354: )) return false;
; Reuse nearby stub.
00102$:
;	quantum/quantum.c:356: if (!ak820_autoshift_before(&record->event)) return false;
	lcall	_ak820_outline_0052
	push	ar7
; @replace 1041 8
	lcall	_ak820_autoshift_before
	pop	ar6
	pop	ar7
	jc	00106$
_ak820_exit_049 = .
	ljmp	_ak820_tailshare_00026
00106$:
;	quantum/quantum.c:360: if (!ak820_leader_process((keyrecord_t AK820_STATE_MEM *)record)) return false;
	lcall	_ak820_outline_0126
; @replace 1050 20
	push	ar6
	lcall	_ak820_leader_process
	pop	ar6
	pop	ar7
	jnc	_ak820_exit_049
; Reuse nearby stub.
00111$:
;	quantum/quantum.c:363: if (!ak820_tap_dance_process((keyrecord_t AK820_STATE_MEM *)record)) return false;
	lcall	_ak820_outline_0126
	push	ar7
	push	ar6
	lcall	_ak820_tap_dance_process
	pop	ar6
	pop	ar7
	jnc	_ak820_exit_049
; Reuse nearby stub.
00113$:
;	quantum/quantum.c:373: ak820_combo_process((keyrecord_t AK820_STATE_MEM *)record) &&
	lcall	_ak820_outline_0126
	lcall	_ak820_combo_process
; @replace 1129 8
	mov	a,r4
	lcall	_ak820_outline_0087
	lcall	_ak820_key_override_process
	jnc	00105$
	jnb	_ak820_override_report_due,00935$
	lcall	_send_keyboard_report
00935$:
	ljmp	_ak820_tailshare_00027
00105$:
;	quantum/quantum.c:401: send_keyboard_report();
	lcall	_send_keyboard_report
; @replace 1148 16
;	-----------------------------------------
_process_ak820_nkro:
	lcall	_ak820_outline_0104
;	quantum/quantum.c:412: if (keycode < QK_MAGIC_NKRO_ON || keycode > QK_MAGIC_TOGGLE_NKRO) return true;
	cjne	r7,#0x70,00101$
	mov	a,r6
	add	a,#0xef
	add	a,#0xfd
	jnc	00102$
;	free result
00101$:
	ljmp	_ak820_tailshare_00027
; @replace 1335 10
	pop	ar4
	pop	ar5
	pop	ar6
	pop	ar7
	jz	_ak820_exit_048
; Reuse nearby direct.
00256$:
;	quantum/quantum.c:545: process_ak820_override((keyrecord_t AK820_STATE_MEM *)record) &&
	lcall	_ak820_outline_0126
	push	ar7
; @replace 1396 8
	jnz	00118$
;	quantum/quantum.c:589: true)) {
00117$:
;	quantum/quantum.c:590: return false;
_ak820_exit_048 = .
	ljmp	_ak820_tailshare_00026
00118$:
;	quantum/quantum.c:593: if (record->event.pressed) {
	lcall	_ak820_outline_0002
; @replace 1489 4
	.globl _ak820_outline_0155
	.globl _ak820_outline_0191
	.globl _ak820_outline_0202
	.globl _ak820_outline_0204
	.globl _ak820_override_report_due
