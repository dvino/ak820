; @module quantum/action.asm
; @before 5be283a1c234d746a0fa3f512f3bff490f743ca15a2a993d9568734337def5d3
; @after 14b2006ad8edd61227971556c2db2885fd49c3ceedb23bb59697c37ccacb8be1
; @replace 833 29
00108$:
;	quantum/action.c:126: if (!ak820_tapping_before(&event)) return;
	mov	dptr,#_action_exec_PARM_1
	lcall	_ak820_tapping_before
	jnc	_ak820_exit_035
; Reuse nearby return.
00110$:
;	quantum/action.c:128: if (!ak820_tap_dance_before(&event)) return;
	mov	dptr,#_action_exec_PARM_1
	lcall	_ak820_tap_dance_before
	jnc	_ak820_exit_035
; Reuse nearby return.
00112$:
;	quantum/action.c:134: if (!ak820_autoshift_before(&event)) return;
	lcall	_ak820_combo_before
	jnc	_ak820_exit_035
; Reuse nearby return.
00114$:
;	quantum/action.c:150: if (event.pressed) {
	mov	dptr,#(_action_exec_PARM_1 + 0x0005)
	movx	a,@dptr
	jz	00117$
; Reset transient state before dispatching this press.
 mov dptr,#_ak820_weak_state
 clr a
 movx @dptr,a
 mov dptr,#_ak820_sc_last
 movx @dptr,a
;	quantum/action.c:164: AK820_COPY_RECORD(record.event, &event);
00117$:
	mov	dptr,#_ak820_copy_bytes_PARM_2
	mov	a,#_action_exec_PARM_1
; @replace 887 16
00124$:
;	quantum/action.c:204: if (!ak820_tapping_process(&record)) return;
	mov	dptr,#_action_exec_record_10001_726
	lcall	_ak820_tapping_process
	jnc	_ak820_exit_035
; Reuse nearby return.
00121$:
;	quantum/action.c:206: if (!ak820_autoshift_process(&record)) return;
	mov	dptr,#_action_exec_record_10001_726
	lcall	_ak820_autoshift_process
	jnc	_ak820_exit_035
; Reuse nearby return.
00123$:
;	quantum/action.c:209: process_record(&record);
	mov	dptr,#_action_exec_record_10001_726
	lcall	_process_record
; @replace 909 8
	lcall	_ak820_outline_0011
;	quantum/action.c:224: }
	ljmp	_ak820_leader_task
00129$:
_ak820_exit_035 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_action_exec'
;------------------------------------------------------------
; @replace 961 11
;	quantum/action.c:545: keyrecord_t __xdata *record = (keyrecord_t __xdata *)record_argument;
	mov	dptr,#_process_record_record_argument_10000_737
	lcall	_ak820_outline_0001
;	quantum/action.c:549: if (IS_NOEVENT(record->event)) {
	jz	_ak820_exit_031
;	quantum/action.c:550: return;
; Reuse nearby return.
00102$:
;	quantum/action.c:555: uint16_t current_keycode = get_record_keycode(record, true);
	mov	dptr,#_get_record_keycode_PARM_2
	lcall	_ak820_outline_0071
; @replace 1015 8
	pop	ar5
	pop	ar6
	pop	ar7
	jc	00104$
_ak820_exit_031 = .
	ret
00104$:
;	quantum/action.c:564: oneshot_source = ak820_tapping_source_ptr(&record->event.key);
	lcall	_ak820_outline_0099
; @replace 1024 8
	mov	_oneshot_source,dpl
;	quantum/action.c:568: bool oneshot_pressed = record->event.pressed;
	lcall	_ak820_outline_0023
	mov	r3,a
	jz 00962$
	clr _ak820_tt_series
00962$:
;	quantum/action.c:569: record->keycode = current_keycode;
	lcall	_ak820_outline_0025
	lcall	_ak820_outline_0080
;	quantum/action.c:570: if (!ak820_oneshot_process(current_keycode, oneshot_source, oneshot_pressed)) return;
; @replace 1045 10
	pop	ar4
	pop	ar5
	pop	ar6
	pop	ar7
	jnc	_ak820_exit_031
; Reuse nearby return.
00113$:
;	quantum/action.c:571: if (oneshot_pressed) oneshot_source = 255;
	mov	a,r3
	jz	00115$
; @replace 1197 24
00459$:
	jc	00107$
	mov	a,r2
	add	a,#0xff - 0xa4
	jnc	_ak820_exit_030
; Reuse nearby stub.
00461$:
;	free result
00107$:
	cjne	r2,#0xe0,00462$
00462$:
	jc	00108$
	mov	a,r2
	add	a,#0xff - 0xe7
	jnc	_ak820_exit_030
; Reuse nearby stub.
00464$:
;	free result
00108$:
	cjne	r2,#0x01,00465$
_ak820_exit_030 = .
	ljmp	00165$
00465$:
;	quantum/action.c:636: if (lo >= KC_SYSTEM_POWER && lo <= KC_LAUNCHPAD) {
	cjne	r2,#0xa5,00466$
; @replace 1226 18
;	free result
;	quantum/action.c:637: if (record->keycode >= KC_SYSTEM_POWER && record->keycode <= KC_LAUNCHPAD) {
	lcall	_ak820_outline_0144
	lcall	_ak820_outline_0017
	mov	a,r5
	jnz	00113$
	mov	a,r4
	add	a,#0x5b
	add	a,#0xe2
	jc	00113$
;	free result
;	quantum/action.c:638: owned_usage_key((uint8_t)record->keycode, pressed);
	mov	dptr,#_owned_usage_key_PARM_2
; @replace 1300 8
	mov	dpl, r2
;	quantum/action.c:647: return;
	ljmp	_register_mouse
00120$:
_ak820_exit_032 = .
	ret
00123$:
;	quantum/action.c:649: if (hi < 0x20) {
	cjne	r1,#0x20,00477$
; @replace 1314 21
	mov	dptr,#_process_record_handler_mods_10001_751
	movx	@dptr,a
;	quantum/action.c:651: if (hi & 16) mods <<= 4;
	mov	a,r1
	jnb	acc.4,_ak820_exit_029
; Reuse nearby stub.
00479$:
	mov	a,r7
	lcall	_ak820_outline_0133
;	quantum/action.c:652: goto ordinary;
_ak820_exit_029 = .
	ljmp	00165$
00127$:
;	quantum/action.c:654: if (hi < 0x50) return;
	cjne	r1,#0x50,00480$
00480$:
	jc	_ak820_exit_032
; Reuse nearby return.
00129$:
;	quantum/action.c:655: if (hi < 0x52) {
	cjne	r1,#0x52,00482$
00482$:
; @replace 1448 9
;	quantum/action.c:683: if (pressed) layer_state_set(mask);
	mov	a,_process_record_handler_sloc0_1_0
	jz	00164$
	mov	dpl, r7
	ljmp	_ak820_to_layer
00162$:
;	quantum/action.c:684: } else if (group == 2) {
	cjne	r6,#0x02,00159$
;	quantum/action.c:685: if (!pressed) default_layer_set(mask);
; @replace 1615 11
	mov	dptr,#_register_code_code_10000_867
	movx	@dptr,a
;	quantum/action.c:1269: if (code == KC_NO) {
	mov	r7,a
	jz	_ak820_exit_033
;	quantum/action.c:1270: return;
; Reuse nearby return.
00123$:
;	quantum/action.c:1305: } else if (IS_BASIC_KEYCODE(code)) {
	cjne	r7,#0x04,00198$
00198$:
; @replace 1632 10
	mov	dpl, r7
	push	ar7
	lcall	_add_owned_key
	pop	ar7
	jnc	_ak820_exit_033
; Reuse nearby return.
00104$:
;	quantum/action.c:1312: ak820_dynamic_macro_observe(code, true);
	mov	dptr,#_ak820_dynamic_macro_observe_PARM_2
	lcall	_ak820_outline_0180
; @replace 1703 8
	lcall	_ak820_outline_0180
;	quantum/action.c:1342: }
	ljmp	_register_mouse
00125$:
_ak820_exit_033 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'unregister_code'
;------------------------------------------------------------
; @replace 1719 11
	mov	dptr,#_unregister_code_code_10000_881
	movx	@dptr,a
;	quantum/action.c:1349: if (code == KC_NO) {
	mov	r7,a
	jz	_ak820_exit_033
;	quantum/action.c:1350: return;
; Reuse nearby return.
00121$:
;	quantum/action.c:1382: } else if (IS_BASIC_KEYCODE(code)) {
	cjne	r7,#0x04,00196$
00196$:
; @replace 1736 10
	mov	dpl, r7
	push	ar7
	lcall	_del_owned_key
	pop	ar7
	jnc	_ak820_exit_034
; Reuse nearby return.
00102$:
;	quantum/action.c:1386: ak820_dynamic_macro_observe(code, false);
	mov	dptr,#_ak820_dynamic_macro_observe_PARM_2
	clr	a
; @replace 1813 8
	mov	dpl, r7
;	quantum/action.c:1409: }
	ljmp	_register_mouse
00123$:
_ak820_exit_034 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'tap_code_delay'
;------------------------------------------------------------
; @replace 2107 4
	.globl _ak820_outline_0180
	.globl _ak820_outline_0208
	.globl _ak820_outline_0209
	.globl _ak820_outline_0212
	.globl _ak820_combo_before
	.globl _ak820_to_layer
	.globl _ak820_tt_series

	.globl _ak820_sc_last
	.globl _ak820_weak_state
