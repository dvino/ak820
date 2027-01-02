; @module quantum/vial.asm
; @before 4f132ccf5b9bdaed4ffea45dc4547de298e50b1f1862d5603c4beaf170accd8f
; @after 8ed400bced21206e3dcaaf774e1a1a6f08165d1aa0a0ad36231e1c539d2c7324
; @replace 31 9
	.globl _ak820_combo_reload
	.globl _ak820_nvm_ok
	.globl _ak820_is_raw_packet
	.globl _clear_keyboard
	.globl _action_exec
	.globl _action_exec_PARM_1
	.globl _ak820_zero_bytes
	.globl _ak820_copy_bytes
	.globl _timer_elapsed32
	.globl _timer_read32
; @replace 575 8
_vial_unlock_in_progress::
	.ds 1
_vial_unlock_holding:
	.ds 1
_ak820_macro_unlock::
	.ds 1
;--------------------------------------------------------
; paged external ram data
;--------------------------------------------------------
	.area PSEG    (PAG,XDATA)
; @replace 598 9
; Relocated XDATA.
	.globl _vial_keycode_event_keycode_10000_733
; Relocated XDATA.
_vial_keycode_event_dummy_event_30000_741:
	.ds 15
;--------------------------------------------------------
; absolute external ram data
;--------------------------------------------------------
	.area XABS    (ABS,XDATA)
; @replace 708 12
	addc	a,#(_vial_unlock_combo_rows>>8)
	ljmp	_ak820_tailshare_00034

	.area CSEG (CODE)
; function ak820_outline_0138
_ak820_outline_0138:
	mov	dpl,r3
	mov	dph,r4
	ret

	.area CSEG (CODE)
; function ak820_outline_0149
; @replace 775 10
;	 function vial_unlock_task
;	-----------------------------------------
_vial_unlock_task:
;	quantum/vial.c:79: if (!vial_unlock_in_progress) return;
	jnb	_vial_unlock_in_progress,_ak820_exit_058
; Reuse nearby return.
;	quantum/vial.c:80: for (uint8_t i = 0; i < VIAL_UNLOCK_NUM_KEYS; ++i) {
00131$:
	mov	r7,#0x00
00115$:
; @replace 804 8
	mov	dptr,#_vial_unlock_counter
	mov	a,#0x1e
	movx	@dptr,a
;	quantum/vial.c:84: return;
_ak820_exit_058 = .
	ret
00116$:
;	quantum/vial.c:80: for (uint8_t i = 0; i < VIAL_UNLOCK_NUM_KEYS; ++i) {
	inc	r7
; @replace 1613 80
;	-----------------------------------------
;	 function vial_keycode_event
;	-----------------------------------------
_vial_keycode_event:
; Private ABI. R4 is the edge, DPTR the full action. Both callers are
; below and the interpreter holds its busy flag across either transfer.
 lcall _ak820_outline_0128
 mov r6,a
 mov a,r7
 add a,#-0x20
 add a,#-0x30
 jc 00104$
; A macro uses the low-byte tap of MT and LT. NO and TRNS stay inert.
 mov r7,#0
 mov a,r6
 add a,#-2
 jc 00104$
 ret
00104$:
 mov dptr,#_g_vial_magic_keycode_override
 lcall _ak820_outline_0075
 mov a,r7
 add a,#-32
 jc 00110$
00861$:
 clr _ak820_tt_series
 mov a,r4
 jz 00107$
 lcall _ak820_outline_0126
 ljmp _register_code16
00107$:
 lcall _ak820_outline_0126
 ljmp _unregister_code16
00860$:
; A synchronous macro taps the same fixed chord as an uninterrupted
; Space Cadet tap. No physical or generated tap-hold slot is borrowed.
 jnb _ak820_macro_primitive,00864$
00867$:
 ret
00864$:
 cjne r6,#0x1e,00862$
 mov r6,#0x28
 mov r7,#0
 sjmp 00861$
00862$:
 mov a,r6
 mov r7,#2
 jnb acc.0,00863$
 mov r7,#0x12
00863$:
 anl a,#1
 add a,#0x26
 mov r6,a
 sjmp 00861$
00110$:
; Paired EXT_TAP controls. Reuse scoped handlers directly and leave
; the shared QSID 18 delay between edges. DOWN and UP have no owner.
 cjne r7,#0x52,00855$
 mov a,r6
 add a,#-0x86
 add a,#6
 jc 00856$
 add a,#-0x46
 add a,#6
 jc 00856$
 add a,#-0x26
 add a,#6
 jc 00856$
 ljmp 00853$
00856$:
; A is now exactly the layer 0..5. These commands are only meaningful
; on the paired edges of one synchronous EXT_TAP instruction.
 jb _ak820_macro_primitive,00867$
 mov dptr,#_pin_to_pinmask
 movc a,@a+dptr
 mov ar3,r4
 mov r4,a
 mov r2,#0xe0
 mov a,r6
 jb acc.6,00857$
 clr _ak820_tt_series
 ljmp _ak820_osl_edge
00857$:
 jb acc.5,00859$
 ljmp _ak820_macro_tt
00859$:
 clr _ak820_tt_series
 mov a,r3
 jnz 00119$
 mov dpl,r4
 lcall _save_default_layer
 sjmp 00858$
00855$:
 clr _ak820_tt_series
 cjne r7,#0x7c,00851$
 mov a,r6
 add a,#-16
 add a,#-6
 jnc 00852$
 add a,#-2
 add a,#-7
 jnc 00860$
 add a,#-49
 add a,#-3
 jnc 00854$
 add a,#-5
 jnc 00852$
 jz 00854$
 add a,#-2
 add a,#-3
 jnc 00852$
 add a,#-19
 add a,#-3
 jnc 00852$
 cjne r6,#0x7b,00853$
 sjmp 00852$
00851$:
 cjne r7,#0x7e,00853$
 mov a,r6
 add a,#-3
 jc 00853$
00854$:
; Reuse the same non-recursive Combo, Leader and language controls.
 mov a,r4
 jz 00119$
 jb _ak820_macro_primitive,00119$
 mov ar3,r4
 mov ar4,r6
 mov ar5,r7
 ljmp _ak820_aux_control
00852$:
 mov a,r4
 jz 00119$
 jb _ak820_macro_primitive,00119$
 mov dptr,#_ak820_dynamic_macro_process_PARM_2
 movx @dptr,a
 mov dpl,r6
 lcall _ak820_dynamic_macro_process
; A failed flush must stop the macro before any subsequent opcodes.
; Cancel its owned keys too, including a DOWN waiting for a later UP.
00858$:
 lcall _ak820_nvm_ok
 mov a,dpl
 jnz 00119$
 ljmp _clear_keyboard
00119$:
 ret
00853$:
; A paired modifier tap is a real One Shot action. A standalone down/up
; still holds a modifier and never changes the queued One Shot state.
 cjne r7,#0x52,00868$
 jb _ak820_macro_primitive,00868$
 mov a,r6
 anl a,#0xe0
 cjne a,#0xa0,00868$
 mov a,r6
 anl a,#15
 jz 00119$
 mov ar3,r4
 mov ar4,r6
 mov r2,#0xe0
 ljmp _ak820_macro_osm
00868$:
 mov dptr,#(_vial_keycode_event_dummy_event_30000_741 + 5)
 mov a,r4
 movx @dptr,a
 mov dptr,#_vial_keycode_event_dummy_event_30000_741
 mov a,#0xf0
 movx @dptr,a
 inc dptr
 movx @dptr,a
 lcall _timer_read
 lcall _ak820_outline_0134
 orl ar6,#1
 mov dptr,#(_vial_keycode_event_dummy_event_30000_741 + 2)
 lcall _ak820_outline_0075
 inc dptr
 mov a,#1
 movx @dptr,a
; A pending Tap Dance or Combo can settle during another key's admission.
; The synchronous Vial macro is guarded against nested playback. Exchange
; the six event bytes and nine record bytes with its private frame twice.
	lcall	_ak820_vial_exchange
	lcall	_action_exec
	ljmp	_ak820_vial_exchange
;	 function ak820_vial_exchange
_ak820_vial_exchange:
; Both spans are page-local. Increment only the low byte of each pointer.
	mov	r4,#_action_exec_PARM_1
	mov	r5,#_vial_keycode_event_dummy_event_30000_741
	mov	r6,#15
00981$:
	mov	dph,#(_action_exec_PARM_1 >> 8)
	mov	dpl,r4
	movx	a,@dptr
	mov	r7,a
	mov	dph,#(_vial_keycode_event_dummy_event_30000_741 >> 8)
	mov	dpl,r5
	movx	a,@dptr
	xch	a,r7
	movx	@dptr,a
	mov	dph,#(_action_exec_PARM_1 >> 8)
	mov	dpl,r4
	mov	a,r7
	movx	@dptr,a
	inc	r4
	inc	r5
	djnz	r6,00981$
_ak820_exit_057 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'vial_keycode_down'
;------------------------------------------------------------
;keycode       Allocated with name '_vial_keycode_down_keycode_10000_742'
; @replace 1695 12
;	-----------------------------------------
;	 function vial_keycode_down
;	-----------------------------------------
_vial_keycode_down:
 mov r4,#1
 ljmp _vial_keycode_event
;------------------------------------------------------------
;Allocation info for local variables in function 'vial_keycode_up'
;------------------------------------------------------------
;keycode       Allocated with name '_vial_keycode_up_keycode_10000_744'
; @replace 1709 13
;	-----------------------------------------
;	 function vial_keycode_up
;	-----------------------------------------
_vial_keycode_up:
 mov r4,#0
 ljmp _vial_keycode_event
;------------------------------------------------------------
;Allocation info for local variables in function 'vial_keycode_tap'
;------------------------------------------------------------
;keycode       Allocated with name '_vial_keycode_tap_keycode_10000_746'
; @replace 2202 11
	.globl _ak820_outline_0167
	.globl _ak820_outline_0175
	.globl _ak820_outline_0180
	.globl _ak820_outline_0181
	.globl _ak820_outline_0202
	.globl _ak820_outline_0203
	.globl _ak820_outline_0204
	.globl _ak820_outline_0208
	.globl _ak820_outline_0210
	.globl _ak820_outline_0211
	.globl _ak820_outline_0138

	.globl _ak820_macro_primitive
	.globl _ak820_dynamic_macro_process_PARM_2
	.globl _ak820_dynamic_macro_process
	.globl _ak820_aux_control
	.globl _ak820_macro_tt
	.globl _ak820_tt_series

	.globl _pin_to_pinmask
	.globl _ak820_osl_edge
	.globl _save_default_layer

	.globl _ak820_macro_osm
