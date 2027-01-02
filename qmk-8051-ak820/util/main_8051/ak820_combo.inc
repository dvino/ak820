; @module ak820_combo.asm
; @before 2569edfd3cebe1e51523e199b9f97e89eb1c9d17e3dc300dda3a158f92b2a71b
; @after c02656c68192e952748e658bee98bb95a0810d84b018aa351de3665353acf97f
; @replace 555 11
_enabled:
	.ds 1
_settle_sloc0_1_0:
	.ds 1
_ak820_tt_series::
	.ds 1
_ak820_combo_shift_owner::
	.ds 1
;--------------------------------------------------------
; paged external ram data
;--------------------------------------------------------
; @replace 896 8
;	assignBit
	clr	_active
;	keyboards/ajazz/ak820/ak820_combo.c:263: cancelled = true;
;	assignBit
	clr	_ak820_combo_shift_owner
	setb	_cancelled
;	keyboards/ajazz/ak820/ak820_combo.c:264: }
	ret
;------------------------------------------------------------
; @replace 1031 8
	mov a,#1
	movc a,@a+dptr
	mov r1,a
	push dpl
	mov a,dpl
	rr a
	anl a,#7
	orl a,#0xd8
	mov dptr,#_ak820_combo_owner
	movx @dptr,a
	mov dptr,#_winner
	mov a,r0
	movx @dptr,a
	inc dptr
; @replace 1111 10
	lcall	_ak820_outline_0066
	mov	dptr,#(_work + 0x0007)
	lcall	_ak820_outline_0075
;	keyboards/ajazz/ak820/ak820_combo.c:436: process_record(&saved);
; A successful prefix gives Auto Shift the same saved event that would
; otherwise enter process_record. A synchronous callback can cancel it.
; The winner store leaves the high byte in A. Generated controls and other
; 16-bit actions go directly to their existing handlers and never own a press.
	jnz	00901$
	mov	dptr,#_work
	lcall	_ak820_autoshift_process
	jb	_cancelled,00116$
	jc	00901$
	setb	_ak820_combo_shift_owner
	sjmp	00116$
00901$:
	mov	dptr,#_ak820_combo_owner
	movx	a,@dptr
	mov	dptr,#_work
	lcall	_ak820_generated_dispatch
;	keyboards/ajazz/ak820/ak820_combo.c:439: while (!cancelled && prefix < replay_end) {
00116$:
00104$:
	jb	_cancelled,00106$
; @replace 1128 8
	mov	a,r7
	subb	a,r6
	jnc	00106$
;	keyboards/ajazz/ak820/ak820_combo.c:440: process_record(&work.press[prefix]);
; Each replayed suffix press also interrupts the shorter winning prefix.
 mov dptr,#_ak820_sc_last
 clr a
 movx @dptr,a
	mov	a,r7
	lcall	_ak820_outline_0117
	lcall	_ak820_outline_0126
	lcall	_process_record
; @replace 1146 9
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_combo.c:444: return !cancelled;
	mov	c,_cancelled
	cpl	c
;	keyboards/ajazz/ak820/ak820_combo.c:445: }
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_combo_tick'
; @replace 1159 15
;	-----------------------------------------
;	 function ak820_combo_tick
;	-----------------------------------------
_ak820_combo_tick:
;	keyboards/ajazz/ak820/ak820_combo.c:447: if (held && !active && (uint16_t)(now - saved.event.time) >= AK820_COMBO_TERM) return settle();
	mov	a,_held
	jz	00102$
	jb	_active,00102$
	lcall	_ak820_outline_0128
	mov	dptr,#_ak820_combo_tick_now_10000_673
	lcall	_ak820_outline_0127
	mov	dptr,#(_work + 0x0002)
	lcall	_ak820_outline_0066
	mov	dptr,#_ak820_combo_tick_now_10000_673
	lcall	_ak820_outline_0044
; @replace 1178 38
	subb	a,r4
	mov	a,r7
	subb	a,r5
	jc	00102$
	ljmp	_settle
00102$:
;	keyboards/ajazz/ak820/ak820_combo.c:448: return true;
	setb	c
;	keyboards/ajazz/ak820/ak820_combo.c:449: }
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'release'
; The only caller is action_exec, after physical tapping admission and
; Tap Dance. Its six-byte XDATA event remains live throughout this call.
; Return a normal event through autoshift_before, consume each owner release.
; function ak820_combo_before
_ak820_combo_before::
	mov	a,_held
	jz	00910$
	mov	dptr,#(_action_exec_PARM_1 + 4)
	movx	a,@dptr
	jz	00910$
	inc	dptr
	movx	a,@dptr
	jnz	00910$
	mov	r6,#_action_exec_PARM_1
	mov	r7,#(_action_exec_PARM_1 >> 8)
	lcall	_ak820_outline_0056
	cjne	a,#16,00911$
00911$:
	jnc	00910$
	lcall	_ak820_outline_0212
	mov	r1,a
	lcall	_ak820_outline_0092
	cjne	a,#8,00912$
00912$:
	jnc	00910$
	add	a,r1
	jb	_active,00913$
	push	acc
	lcall	_settle
	pop	acc
	jnc	00914$
	jb	_active,00913$
00910$:
	mov	dptr,#_action_exec_PARM_1
	ljmp	_ak820_autoshift_before
00914$:
	clr	c
	ret
00913$:
	mov	r7,a
	mov	r6,#0x00
00110$:
	clr	c
	mov	a,r6
	subb	a,_held
	jnc	00910$
;	keyboards/ajazz/ak820/ak820_combo.c:464: if (owners[i] != id) continue;
	mov	a,r6
	add	a, #_owners
	mov	r4,a
; @replace 1217 8
	addc	a, #(_owners >> 8)
	lcall	_ak820_outline_0137
	movx	a,@dptr
	cjne	a,ar7,00107$
; The matched slot address R4:R5 is live across the nested callback.
; The iterator and the ID are dead. Cancellation invalidates the slot.
	jb	_ak820_combo_shift_owner,00915$
	mov	dptr,#_action_exec_PARM_1
	push	ar4
	push	ar5
	lcall	_ak820_autoshift_before
	pop	ar5
	pop	ar4
	jnc	00106$
	jnb	_active,00106$
00915$:
;	keyboards/ajazz/ak820/ak820_combo.c:469: owners[i] = owners[--held];
	dec	_held
	mov	a,_held
	add	a, #_owners
; @replace 1241 23
	nop
	clr	a
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_combo.c:481: process_record(&saved);
; On the last member, use the actual release time even across timer wrap.
; Keep the saved physical coordinates for as_owner. No new RAM is required.
	jnb	_ak820_combo_shift_owner,00916$
	mov	dptr,#(_action_exec_PARM_1 + 2)
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	mov	r6,a
	mov	dptr,#(_work + 2)
	mov	a,r7
	movx	@dptr,a
	inc	dptr
	mov	a,r6
	movx	@dptr,a
	mov	dptr,#_work
	lcall	_ak820_autoshift_before
	clr	_ak820_combo_shift_owner
	sjmp	00106$
00916$:
	mov	dptr,#_ak820_combo_owner
	movx	a,@dptr
	mov	dptr,#_work
	lcall	_ak820_generated_dispatch
00106$:
;	keyboards/ajazz/ak820/ak820_combo.c:484: return false;
	clr	c
	ret
00107$:
;	keyboards/ajazz/ak820/ak820_combo.c:463: for (uint8_t i = 0; i < held; ++i) {
	inc	r6
	sjmp	00110$
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_combo_process'
;------------------------------------------------------------
;sloc1         Allocated with name '_ak820_combo_process_sloc1_1_0'
; @replace 1268 10
;i             Allocated with name '_ak820_combo_process_i_40001_706'
;------------------------------------------------------------
;	keyboards/ajazz/ak820/ak820_combo.c:497: ak820_combo_result_t ak820_combo_process(keyrecord_t AK820_STATE_MEM *record) {
;	-----------------------------------------
;	-----------------------------------------
; A = 50..52. Carry is set if and only if the command changes state.
; function ak820_cm_needed
_ak820_cm_needed:
	cjne a,#0x52,00511$
	setb c
	ret
00511$:
	mov c,_enabled
	jb acc.0,00512$
	cpl c
00512$:
	ret
; Generated controls cannot recursively settle the buffered chord.
; Changing state cancels its owners and unreported suffix via clear_keyboard.
; function ak820_generated_cm
_ak820_generated_cm::
	mov a,r3
	jz 00513$
	mov a,r4
	lcall _ak820_cm_needed
	jnc 00513$
	cpl _enabled
	ljmp _clear_keyboard
00513$:
	ret
;	 function ak820_combo_process
_ak820_combo_process:
	lcall	_ak820_outline_0128
	mov	dptr,#_ak820_combo_process_record_10000_685
	lcall	_ak820_outline_0127
; @replace 1295 79
00103$:
;	keyboards/ajazz/ak820/ak820_combo.c:500: return !held || active || settle();
	mov	a,_held
	jz	00162$
	jnb	_active,_ak820_exit_000
; Reuse nearby stub.
00162$:
	setb	c
	ret
00104$:
;	keyboards/ajazz/ak820/ak820_combo.c:501: uint16_t code = record->keycode;
	lcall	_ak820_outline_0025
	lcall	_ak820_outline_0051
;	keyboards/ajazz/ak820/ak820_combo.c:502: if (code >= QK_COMBO_ON && code <= QK_COMBO_TOGGLE) {
	cjne r3,#0x7c,00115$
	mov a,r2
	add a,#-0x50
	add a,#-3
	jc 00115$
;	keyboards/ajazz/ak820/ak820_combo.c:503: if (record->event.pressed) {
	lcall	_ak820_outline_0002
	jz	00113$
	mov a,r2
	lcall _ak820_cm_needed
	jnc 00113$
;	keyboards/ajazz/ak820/ak820_combo.c:506: if (held && !active && !settle()) return false;
	mov	a,_held
	jz	00107$
	jb	_active,00107$
	lcall	_settle
	jnc	_ak820_exit_002
; Reuse nearby return.
00107$:
;	keyboards/ajazz/ak820/ak820_combo.c:507: enabled = next;
	cpl _enabled
;	keyboards/ajazz/ak820/ak820_combo.c:508: clear_keyboard();
	lcall	_clear_keyboard
00113$:
;	keyboards/ajazz/ak820/ak820_combo.c:511: return false;
	clr	c
_ak820_exit_002 = .
	ret
00115$:
;	keyboards/ajazz/ak820/ak820_combo.c:513: if (!enabled || !valid) return true;
	jnb	_enabled,00117$
; @replace 1382 107
	mov	dptr,#_ak820_combo_process_record_10000_685
	lcall	_ak820_outline_0066
	lcall	_ak820_outline_0041
	jnz	00125$
	setb	c
	ret
00125$:
;	keyboards/ajazz/ak820/ak820_combo.c:520: if (active) return true;
	jnb	_active,00127$
	setb	c
	ret
00127$:
;	keyboards/ajazz/ak820/ak820_combo.c:521: if (!record->event.pressed || !COMBO_INPUT(code)) return !held || settle();
	mov a,r3
	jnz 00128$
	mov a,r2
	add a,#-4
	add a,#-191
	jnc 00129$
	add a,#-10
	add a,#-19
	jnc 00129$
00128$:
	mov	a,_held
	jz	00177$
_ak820_exit_000 = .
00178$:
 lcall _settle
 mov dptr,#(_action_exec_PARM_1 + 5)
 movx a,@dptr
 jz 00179$
 mov dptr,#_ak820_sc_last
 clr a
 movx @dptr,a
00179$:
 ret
00177$:
	setb	c
	ret
00129$:
;	keyboards/ajazz/ak820/ak820_combo.c:523: if (!ak820_nvm_ok()) return !held || settle();
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jnz	00135$
	mov	a,_held
	jnz	_ak820_exit_000
; Reuse nearby stub.
00180$:
	setb	c
	ret
00135$:
;	keyboards/ajazz/ak820/ak820_combo.c:525: if (held) {
	mov	a,_held
; @replace 1520 15
	jc	00150$
;	keyboards/ajazz/ak820/ak820_combo.c:529: unmatched:
00141$:
;	keyboards/ajazz/ak820/ak820_combo.c:530: if (!settle()) return false;
	lcall 00178$
	jnc	_ak820_exit_001
; Reuse nearby return.
00143$:
;	keyboards/ajazz/ak820/ak820_combo.c:531: if (active) return true;
	jnb	_active,00147$
	setb	c
_ak820_exit_001 = .
	ret
00147$:
;	keyboards/ajazz/ak820/ak820_combo.c:533: if (!match(record->keycode)) return true;
	mov	dptr,#_ak820_combo_process_record_10000_685
; @replace 1617 4
	.globl _ak820_outline_0184
	.globl _ak820_outline_0212
	.globl _ak820_outline_0144
_ak820_outline_0144 = _ak820_outline_0137 + 1
	.globl _action_exec_PARM_1
	.globl _ak820_autoshift_process
	.globl _ak820_autoshift_before
	.globl _ak820_combo_saved
_ak820_combo_saved = _work
	.globl _ak820_generated_dispatch
	.globl _ak820_combo_owner

	.globl _ak820_sc_last
