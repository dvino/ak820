; @module quantum/action_util.asm
; @before 877c3dd0ca1a8c7e6227ff7ef5c222c7d2a68dacdd37fe2f12448b8972b146f9
; @after aaefb40ac1ced9a6139925d7803e63096f667d26c5a477314dc2192f3a736919
; @replace 581 9
_ak820_macro_cancelled::
	.ds 1
_ak820_print_blocked_sloc0_1_0:
	.ds 1
_ak820_ec_swap::
	.ds 1
;--------------------------------------------------------
; paged external ram data
;--------------------------------------------------------
; @replace 826 24
	mov a,dph
	cjne a,#0x70,00001$
	mov a,dpl
	clr c
	subb a,#35
	jc 00002$
00001$:
	mov dpl,#1
	ret
00002$:
	mov a,dpl
	rl a
	mov dptr,#_magic_commands
	push ar7
	mov r7,a
	movc a,@a+dptr
	mov b,a
	mov a,r7
	inc a
	movc a,@a+dptr
	mov r7,a
	mov a,b
	jnz 00003$
	pop ar7
; @replace 920 8
	movx @dptr,a
	inc dptr
	mov a,r7
	movx @dptr,a
	mov c,acc.3
	mov _ak820_ec_swap,c
	mov a,b
	mov c,acc.3
	anl a,#4
	mov acc.6,c
; @replace 1283 10
	mov	a,#0x01
	add	a, r6
	lcall	_ak820_outline_0113
	lcall	_ak820_macro_change
	jnc	_ak820_exit_037
; Reuse nearby return.
00102$:
;	quantum/action_util.c:490: if (key_refs[code]++) return false;
	lcall	_ak820_outline_0031
	mov	r4,a
; @replace 1294 8
	lcall	_ak820_outline_0147
	mov	a,r4
	jz	00104$
	clr	c
_ak820_exit_037 = .
	ret
00104$:
;	quantum/action_util.c:491: ++distinct_keys;
	mov	dptr,#_distinct_keys
; @replace 1378 10
	mov	r5,a
	mov	r6,#0x00
	lcall	_ak820_outline_0175
	lcall	_ak820_macro_change
	jnc	_ak820_exit_038
; Reuse nearby return.
00102$:
;	quantum/action_util.c:502: if (!key_refs[code] || --key_refs[code]) return false;
	lcall	_ak820_outline_0031
	mov	r4,a
; @replace 1391 8
	mov	a,r4
	jz	00104$
00103$:
	clr	c
_ak820_exit_038 = .
	ret
00104$:
;	quantum/action_util.c:503: --distinct_keys;
	mov	dptr,#_distinct_keys
; @replace 1474 8
;	-----------------------------------------
;	 function clear_owned_usages
;	-----------------------------------------
_clear_owned_usages:
	mov	_ak820_override_extra,#0
;	quantum/action_util.c:528: for (uint8_t i = 0; i < USAGE_COUNT; ++i) usage_refs[i] = 0;
	mov	r7,#0x00
00104$:
	cjne	r7,#0x1e,00141$
; @replace 1526 9
;	quantum/action_util.c:533: uint8_t which = code >= KC_AUDIO_MUTE;
	cjne	r7,#0xa8,00195$
00195$:
	cpl	c
	clr	a
	rlc	a
	mov	r6,a
;	quantum/action_util.c:534: uint8_t index = code - KC_SYSTEM_POWER;
; @replace 1564 11
	mov	a,r4
	orl	ar2,a
	lcall	_ak820_outline_0186
	lcall	_ak820_macro_change
	jnc	_ak820_exit_036
; Reuse nearby return.
00102$:
	.globl _ak820_usage_owned
_ak820_usage_owned = .
;	quantum/action_util.c:538: if (pressed) {
	mov	a,r3
	jz	00114$
;	quantum/action_util.c:539: if (usage_refs[index]++) return;
; @replace 1581 10
	inc	a
	lcall	_ak820_outline_0138
	movx	@dptr,a
	mov	a,r2
	jnz	_ak820_exit_036
; Reuse nearby return.
00104$:
;	quantum/action_util.c:540: usage_next[node] = usage_next[which];
	mov	a,r5
	add	a, #_usage_next
; @replace 1623 8
	movx	@dptr,a
	mov	a,r3
	jz	00106$
00105$:
_ak820_exit_036 = .
	ret
00106$:
;	quantum/action_util.c:544: uint8_t previous = which;
	mov	dptr,#_owned_usage_key_previous_30001_478
; @replace 1753 8
	mov	dptr,#_ak820_key_override_sync_PARM_2
	movx	@dptr,a
	mov	dpl, r7
	lcall	_ak820_key_override_sync
	clr	_ak820_override_report_due
;	quantum/action_util.c:810: keyboard_report->mods = ak820_key_override_mods(keyboard_report->mods);
	mov	dptr,#_actual_keyboard_report
	movx	a,@dptr
	mov	dpl,a
; @replace 1830 13
	movx	@dptr,a
	mov	dptr,#_send_keyboard_report_projected_10003_494
	lcall	_ak820_copy_bytes
;	quantum/action_util.c:862: uint8_t overlay_key = ak820_key_override_key();
; An extra usage is never a keyboard array index. Track the desired owner
; while projecting a keyboard-only replacement into the outgoing report.
	mov	_ak820_override_next,#0
	mov	dptr,#_ak820_override_source
	movx	a,@dptr
	inc	a
	jz	00920$
	lcall	_ak820_key_override_key
	mov	a,dpl
	jz	00920$
	mov	r7,a
	cjne	a,#0xa5,00921$
00921$:
	jc	00245$
	mov	_ak820_override_next,a
00920$:
	ljmp	00124$
00245$:
;	quantum/action_util.c:865: if (keyboard_protocol && keymap_config.nkro) {
	mov	dptr,#_keyboard_protocol
; @replace 1923 8
	inc	r7
;	quantum/action_util.c:879: projected_ready: ;
	sjmp	00131$
00124$:
; Release the old usage before sending the new keyboard modifier projection.
; Use the held snapshot even if a storage fault has invalidated the row.
	mov	a,_ak820_override_extra
	jz	00922$
	cjne	a,_ak820_override_next,00923$
	sjmp	00922$
00923$:
	clr	c
	lcall	_ak820_extra_emit
00922$:
;	quantum/action_util.c:893: if (ak820_copy_bytes(&last_report, AK820_REPORT_OUT, report_bytes)) host_keyboard_send(AK820_REPORT_OUT);
	lcall	_ak820_outline_0198
	mov	a,#_send_keyboard_report_projected_10003_494
	movx	@dptr,a
; @replace 1937 12
	mov	dptr,#_send_keyboard_report_last_report_10005_507
	lcall	_ak820_copy_bytes
	jnc	00133$
	mov	dptr,#_send_keyboard_report_projected_10003_494
; Press a changed usage after keyboard publication, even on an unchanged
; keyboard report. This runs synchronously on the nonrecursive foreground path.
	mov	a,_ak820_override_next
	jnz	00930$
	mov	_ak820_override_extra,a
	ljmp	_host_keyboard_send
00930$:
	lcall	_host_keyboard_send
00133$:
	mov	a,_ak820_override_next
	cjne	a,_ak820_override_extra,00924$
00925$:
	ret
00924$:
	mov	_ak820_override_extra,a
	jz	00925$
	setb	c
; A is a validated A5..C2 or CD..DF. Carry is set on press and clear on
; release. Bypass macro ownership without changing the primitive flag.
; function ak820_extra_emit
_ak820_extra_emit:
	mov	r7,a
	clr	a
	rlc	a
	mov	r3,a
	cjne	r7,#0xcd,00926$
00926$:
	jc	00927$
	mov	dpl,r7
	mov	dph,r3
	lcall	_mousekey_change_8051
	ljmp	_mousekey_send
00927$:
	mov	a,r7
	add	a,#-165
	mov	r7,a
	mov	r5,a
	inc	r5
	inc	r5
	cjne	a,#3,00928$
00928$:
	cpl	c
	clr	a
	rlc	a
	mov	r6,a
	ljmp	_ak820_usage_owned
;------------------------------------------------------------
;Allocation info for local variables in function 'get_mods'
;------------------------------------------------------------
;	quantum/action_util.c:920: uint8_t get_mods(void) {
; @replace 2119 8
	.db #0x03	; 3
	.db #0x04	; 4
	.db #0x03	; 3
	.db #0x06	; 6
	.db 0,0,0,0
	.db 8,5,8,4,8,6
	.area CSEG    (CODE)
	.area XINIT   (CODE)
__xinit__real_mods:
	.db #0x00	; 0
; @replace 2187 4
	.globl _ak820_outline_0196
	.globl _ak820_outline_0198
	.globl _ak820_outline_0210
	.globl _ak820_outline_0212
	.globl _ak820_override_extra
	.globl _ak820_override_next
	.globl _mousekey_change_8051
	.globl _mousekey_send
	.globl _ak820_override_report_due

	.globl _ak820_weak_state
_ak820_weak_state = _weak_mods
