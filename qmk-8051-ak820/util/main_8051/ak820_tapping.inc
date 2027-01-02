; @module ak820_tapping.asm
; @before 736f02f538b42964cb73efc6cd24d71ca0c1536f96ea285dfe0805a44e902897
; @after 23777aaaef7b996da1b82d8e3e66ce11ae8286dba669b0420410b475eb2f38d8
; @replace 596 9
_may_defer:
	.ds 1
_flow_tap:
	.ds 1
_ak820_osm_unmarked:
	.ds 1
_ak820_tapping_process_sloc0_1_0:
	.ds 1
_ak820_tapping_process_sloc1_1_0:
; @replace 1166 22
;	-----------------------------------------
;	 function clear_os_layer
;	-----------------------------------------
_clear_os_layer:
	lcall _ak820_osl_reset
	ljmp _ak820_layer_refresh
;------------------------------------------------------------
;Allocation info for local variables in function 'set_oneshot'
;------------------------------------------------------------
;sloc0         Allocated with name '_set_oneshot_sloc0_1_0'
; @replace 1251 8
	jnz	00107$
	ret
00107$:
;	keyboards/ajazz/ak820/ak820_tapping.c:93: oneshot_use_held();
	lcall _ak820_osm_use
	lcall	_oneshot_use_held
;	keyboards/ajazz/ak820/ak820_tapping.c:94: if (os_layer_source == NONE) clear_os_layer();
	mov	dptr,#_os_layer_source
	movx	a,@dptr
; @replace 1510 8
	mov r2,a
	inc dptr
	movx a,@dptr
	mov r3,a
	jz 00899$
	clr _ak820_tt_series
00899$:
	cjne r5,#0x7c,00823$
	cjne r4,#0x7b,00821$
	sjmp 00822$
00821$:
; @replace 1538 8
	cjne r5,#0x51,00828$
00826$:
	ljmp 00848$
00825$:
	mov a,r2
	jnb acc.7,00853$
	lcall _ak820_aux_control
	ljmp 00851$
00853$:
	ljmp 00849$
00828$:
	cjne r5,#0x52,00825$
	mov r5,a
; @replace 1606 73
	lcall _ak820_layer_refresh
	ljmp 00848$
00841$:
	cjne r5,#4,00846$
	lcall _ak820_osl_edge
	sjmp 00848$
00846$:
	mov a,r3
	cjne r5,#7,00849$
	jnz 00848$
	mov dpl,r4
	lcall _save_default_layer
	sjmp 00848$
00849$:
	setb c
	sjmp 00851$
00848$:
; @replace 2386 15
	push	ar6
	lcall	_decide
	pop	ar6
	pop	ar7
	jnc	_ak820_exit_021
; Reuse nearby return.
00116$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1087: if (!count) return; /* A dispatch cancelled every owner. */
	lcall	_ak820_outline_0190
	jz	_ak820_exit_021
; Reuse nearby return.
00120$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1089: --count;
	lcall	_ak820_outline_0190
	dec	a
; @replace 2428 8
;	keyboards/ajazz/ak820/ak820_tapping.c:1096: static void commit_pending(void) {
;	-----------------------------------------
;	 function commit_pending
;	-----------------------------------------
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
;
_commit_pending:
;	keyboards/ajazz/ak820/ak820_tapping.c:1097: uint8_t id = pending;
	mov	dptr,#_commit_pending_id_10000_739
	mov	a,_pending
; @replace 2477 8
;	keyboards/ajazz/ak820/ak820_tapping.c:1107: if (!IS_EVENT(*event)) return;
	mov	dptr,#_ak820_tapping_discard_event_10000_741
	lcall	_ak820_outline_0001
	jnz	00102$
_ak820_exit_021 = .
	ret
00102$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1108: uint8_t id = source_of(event->key);
	lcall	_ak820_outline_0052
; @replace 2682 19
00129$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1150: if (event->pressed == ((source_state_get(id) & SOURCE_ACTIVE) != 0)) return false;
	lcall	_ak820_outline_0002
	mov	r1,a
	mov	a,r2
	anl	a,#0x01
	cjne	a,ar1,00131$
	clr	c
	ret
00131$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1151: ak820_source_state[id] ^= SOURCE_ACTIVE;
; @replace 2771 8
	mov	r7, dpl
;	keyboards/ajazz/ak820/ak820_tapping.c:1171: if (id == NONE) return true;
	cjne	r7,#0xff,00102$
	setb	c
_ak820_exit_024 = .
	ret
00102$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1172: code = record->keycode;
	mov	dptr,#_ak820_tapping_process_record_10000_769
; @replace 2803 10
	mov	a,r6
	movx	@dptr,a
	lcall	_ak820_outline_0138
	lcall	_layers
	jnc	_ak820_exit_024
; Reuse nearby return.
00104$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1215: kind = code >> 8;
	mov	ar6,r4
;	keyboards/ajazz/ak820/ak820_tapping.c:1218: if ((kind >= 0x40 && kind <= 0x45) && (code & 0x00f0) == 0x00f0 && id >= MATRIX_ROWS * MATRIX_COLS) return false;
; @replace 2821 13
	anl	a,r1
	mov	r5,a
	mov	r6,#0x00
	cjne	r5,#0xf0,00107$
	cjne	r7,#0x80,00383$
00383$:
	jnc	_ak820_exit_024
; Reuse nearby return.
00107$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1223: if (code >= SC_LCPO && code <= SC_SENT) {
	clr	c
	mov	a,r1
; @replace 2888 8
00391$:
	jc	00117$
00116$:
	setb	c
_ak820_exit_022 = .
	ret
00117$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1245: if (kind >= 0x40 && (kind & 15) >= MAX_LAYER) return false;
	cjne	r6,#0x40,00393$
; @replace 2899 10
	mov	ar5,r6
	anl	ar5,#0x0f
	cjne	r5,#0x06,00395$
00395$:
	jnc	_ak820_exit_022
; Reuse nearby return.
00120$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1246: if (record->event.pressed) {
	mov	dptr,#_ak820_tapping_process_record_10000_769
	lcall	_ak820_outline_0076
; @replace 2930 9
	jb	_ak820_tapping_process_sloc0_1_0,00159$
	anl	ar0,#0xf0
	mov	r1,#0x00
	cjne	r0,#0xf0,00159$
00158$:
;	assignBit
	clr	_ak820_tapping_process_sloc1_1_0
	sjmp	00160$
; @replace 2958 18
	lcall	_ak820_outline_0086
	mov	dptr,#(_dual + 0x0007)
	lcall	_ak820_outline_0107
;	keyboards/ajazz/ak820/ak820_tapping.c:1252: if (may_defer && (taps || flow_tap)) press_tap();
	jnb	_may_defer,_ak820_exit_020
; Reuse nearby stub.
00403$:
	lcall	_ak820_outline_0207
	jnz	00125$
	jnb	_flow_tap,_ak820_exit_020
; Reuse nearby stub.
00405$:
00125$:
	lcall	_press_tap
_ak820_exit_020 = .
	ljmp	00153$
00152$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1257: } else if (id == pending) {
	mov	a,r7
; @replace 2985 9
;	keyboards/ajazz/ak820/ak820_tapping.c:1263: if (sc_mods) add_owned_mods(sc_mods);
	mov	dptr,#_ak820_tapping_process_sc_mods_10000_770
	movx	a,@dptr
	mov	r3,a
	jz	00131$
	mov	dpl, r3
	push	ar7
	push	ar6
; @replace 3004 9
	lcall	_ak820_outline_0199
	anl	ar0,#0xf0
	mov	r1,#0x00
	cjne	r0,#0xf0,00133$
	jb	_ak820_tapping_process_sloc0_1_0,00133$
	mov	a,r6
	add	a,#0xff - 0x45
	jc	00133$
; @replace 3071 11
;	keyboards/ajazz/ak820/ak820_tapping.c:1283: if (sc_mods) {
	mov	dptr,#_ak820_tapping_process_sc_mods_10000_770
	movx	a,@dptr
	mov	r3,a
	jz	_ak820_exit_016
; Reuse nearby direct.
00416$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1284: del_owned_mods(sc_mods);
	mov	dpl, r3
	lcall	_del_owned_mods
; @replace 3152 8
	lcall	_ak820_outline_0144
	lcall	_process_record
00153$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1304: return false;
_ak820_exit_016 = .
	clr	c
;	keyboards/ajazz/ak820/ak820_tapping.c:1305: }
	ret
;------------------------------------------------------------
; @replace 3163 11
;state         Allocated with name '_ak820_tapping_cancel_state_30000_801'
;------------------------------------------------------------
;	keyboards/ajazz/ak820/ak820_tapping.c:1306: void ak820_tapping_cancel(void) {
;	-----------------------------------------
;	-----------------------------------------
; A = D0..D7 for a Tap Dance slot or D8..DF for the matched Combo row.
; Use the real six-byte event and the saved record's 16-bit code. Do not
; index the 130 physical source flags with an engine identifier.
; R3 = down, R4:R5 = little endian code. Carry returns set for pass-through.
; Both physical encoder directions have ids above the 128 matrix slots.
; They can start a prefix but never serve as its matrix input.
; function ak820_aux_control
_ak820_aux_control:
	cjne r5,#0x7e,00530$
	mov a,r4
	add a,#-3
	jc 00533$
	lcall _caps_word_shift_cancel
	mov a,r3
	jz 00532$
	mov dpl,r4
	mov dph,r5
	lcall _ak820_caps_word_select
	sjmp 00532$
00530$:
	cjne r5,#0x7c,00533$
	cjne r4,#0x58,00531$
	lcall _ak820_generated_leader
	sjmp 00532$
00531$:
	mov a,r4
	add a,#-0x50
	add a,#-3
	jc 00533$
	lcall _ak820_generated_cm
00532$:
	clr c
	ret
00533$:
	setb c
	ret
; function ak820_generated_dispatch
_ak820_generated_dispatch::
	mov r2,a
	mov r0,dpl
	mov r1,dph
	mov a,#5
	add a,dpl
	mov dpl,a
	clr a
	addc a,dph
	mov dph,a
	movx a,@dptr
	mov r3,a
	inc dptr
	inc dptr
	movx a,@dptr
	mov r4,a
	inc dptr
	movx a,@dptr
; The input address remains in R0:R1 for ordinary dispatch. A Combo or TD
; owner cannot be running a modifier and a layer action at the same time.
; Reuse its first timestamp byte (slot+1) for the frozen target or unlock.
	mov r5,a
 mov a,r3
 jz 00400$
 mov dptr,#_ak820_sc_last
 clr a
 movx @dptr,a
00400$:
 mov a,r5
	cjne a,#0x52,00602$
	mov a,r4
	anl a,#0xe0
	mov r5,a
	cjne a,#0xc0,00602$
	sjmp 00606$
00602$:
	mov a,r3
	jz 00603$
	clr _ak820_tt_series
00603$:
	cjne r5,#0x7c,00604$
	cjne r4,#0x16,00514$
	ljmp _ak820_generated_grave
00514$:
 mov a,r4
 add a,#-24
 add a,#-7
 jc 00401$
 ljmp _ak820_generated_sc
00401$:
	lcall _ak820_aux_control
	jnc	_ak820_exit_023
; Reuse nearby return.
00521$:
	mov a,r4
	add a,#-0x77
	add a,#-2
	jc 00610$
	ljmp _ak820_generated_tri
00604$:
	cjne r5,#0x7e,00534$
	ljmp _ak820_aux_control
00534$:
	cjne r5,#0x50,00605$
	mov a,r4
	rl a
	rl a
	rl a
	anl a,#7
	sjmp 00607$
00605$:
	cjne r5,#0xa0,00615$
	ljmp _ak820_osm_edge
00615$:
	cjne r5,#0x80,00616$
	sjmp 00606$
00616$:
	cjne r5,#0xe0,00632$
	sjmp 00606$
00632$:
	cjne r5,#0x20,00610$
00606$:
	mov a,r4
	anl a,#31
00607$:
	inc a
	mov b,a
	clr a
	setb c
00608$:
	rlc a
	djnz b,00608$
	mov r4,a
	cjne r5,#0x80,00609$
	ljmp _ak820_osl_edge
00609$:
	cjne r5,#0xe0,00633$
	mov a,r3
	jnz 00634$
	mov dpl,r4
	ljmp _save_default_layer
00634$:
_ak820_exit_023 = .
	ret
00633$:
	lcall _ak820_engine_slot
	inc dptr
	mov a,r3
	jz 00613$
	mov r6,dpl
	mov dptr,#_ak820_locked
	movx a,@dptr
	anl a,r4
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,r6
	movx @dptr,a
	jz 00614$
	clr _ak820_tt_series
	mov dpl,r4
	ljmp _toggle_lock
00613$:
	movx a,@dptr
	jnz	_ak820_exit_023
; Reuse nearby return.
00614$:
	cjne r5,#0xc0,00610$
	ljmp _ak820_generated_tt
00610$:
	mov dpl,r0
	mov dph,r1
	ljmp _process_record
; The ordinary per-source key cache is only for physical positions.
; A generated GESC saves the resolved key in its own hold slot instead.
; function ak820_generated_grave
_ak820_generated_grave:
	lcall _ak820_engine_slot
	inc dptr
	mov a,r3
	jz 00516$
	push dpl
	lcall _ak820_grave_choice
	pop dpl
	mov dph,#(_ak820_osm_slots >> 8)
	jnz 00515$
	mov a,#0x29
00515$:
	movx @dptr,a
	mov dpl,a
	ljmp _register_code
00516$:
	movx a,@dptr
	mov dpl,a
	ljmp _unregister_code
; function ak820_generated_tri
_ak820_generated_tri:
	lcall _ak820_engine_slot
	inc dptr
	mov a,r3
	jz 00618$
	mov r0,dpl
	cjne r4,#0x77,00617$
	lcall _get_tri_layer_lower_layer
	sjmp 00619$
00617$:
	lcall _get_tri_layer_upper_layer
00619$:
	mov a,dpl
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,r0
	movx @dptr,a
	mov dpl,a
	ljmp _layer_hold_on
00618$:
	movx a,@dptr
	mov dpl,a
	ljmp _layer_hold_off
; Invert on both edges. A qualifying final release instead commits the
; persistent XOR. A different processed key or cancellation ends a series.
; function ak820_generated_tt
_ak820_generated_tt:
	mov dptr,#_ak820_tt_held
	movx a,@dptr
	xrl a,r4
	movx @dptr,a
	mov ar1,r4
	mov dptr,#_ak820_tt_history
	jnb _ak820_tt_series,00625$
	movx a,@dptr
	xrl a,r2
	jnz 00625$
	inc dptr
	movx a,@dptr
	xrl a,r1
	jnz 00625$
	mov dptr,#(_ak820_tt_history + 3)
	lcall _ak820_generated_within
	jnc 00624$
	mov dptr,#(_ak820_tt_history + 2)
	movx a,@dptr
	mov r0,a
	mov a,r3
	jnz 00626$
	lcall _ak820_settings_tapping_toggle
	mov a,dpl
	xrl a,r0
	jnz 00627$
	clr _ak820_tt_series
	mov dpl,r1
	ljmp _layer_xor
00624$:
	clr _ak820_tt_series
00625$:
	mov a,r3
	jz 00628$
	mov r0,#0
00626$:
	setb _ak820_tt_series
	mov dptr,#_ak820_tt_history
	mov a,r2
	movx @dptr,a
	inc dptr
	mov a,r1
	movx @dptr,a
	inc dptr
	cjne r0,#100,00629$
	dec r0
00629$:
	inc r0
	mov a,r0
	movx @dptr,a
00627$:
	mov dptr,#(_ak820_tt_history + 3)
	lcall _ak820_generated_stamp
00628$:
	ljmp _ak820_layer_refresh
; Clear the owner without an intermediate refresh. The next layer_state_set
; publishes the target and removes any pending/held OSL in one pass.
; function ak820_to_layer
_ak820_to_layer::
	mov r0,dpl
	lcall _ak820_osl_reset
	mov dpl,r0
	ljmp _layer_state_set
; function ak820_osl_reset
_ak820_osl_reset:
	mov dptr,#_ak820_os_layer
	clr a
	movx @dptr,a
	mov dptr,#_ak820_osl_previous
	movx @dptr,a
	mov dptr,#_os_layer_source
	dec a
	movx @dptr,a
	clr _os_layer_locked
	ret
; Common physical and generated dispatch. Only the matching owner may
; release a hold. An OSL press replaces any previous hold or pending tap.
; R2 = owner, R3 = down, R4 = mask.
; function ak820_osl_edge
_ak820_osl_edge:
	mov a,r3
	jz 00945$
	mov dptr,#_ak820_os_layer
	movx a,@dptr
	xrl a,r4
	jnz 00940$
	jb _os_layer_locked,00946$
00940$:
	cjne r2,#130,00941$
00941$:
	jc 00943$
; A new generated press keeps the count only for an unconsumed tap
; of this same owner and layer, within both configurable deadlines.
	push ar4
	jnz 00942$
	mov dptr,#_ak820_osl_previous
	movx a,@dptr
	xrl a,r2
	jnz 00942$
	lcall _ak820_osl_within
	jc 00944$
00942$:
	mov dptr,#(_ak820_osl_previous + 1)
	clr a
	movx @dptr,a
00944$:
	push ar2
	lcall _ak820_osl_stamp
	pop ar2
	pop ar4
00943$:
	mov dptr,#_ak820_osl_previous
	clr a
	movx @dptr,a
	mov dptr,#_ak820_os_layer
	mov a,r4
	movx @dptr,a
	mov dptr,#_os_layer_source
	mov a,r2
	movx @dptr,a
	mov c,_os_disabled
	mov _os_layer_used,c
	clr _os_layer_locked
	ljmp _ak820_layer_refresh
00945$:
	mov dptr,#_os_layer_source
	movx a,@dptr
	xrl a,r2
	jnz 00949$
	mov a,#255
	movx @dptr,a
	jnb _os_layer_used,00947$
00946$:
	ljmp _clear_os_layer
00947$:
	cjne r2,#130,00948$
00948$:
	jnc 00955$
	lcall	_ak820_outline_0201
	xrl a,r2
	jnz 00957$
	lcall _ak820_settings_oneshot_toggle
	mov b,dpl
	lcall	_ak820_outline_0207
	sjmp 00956$
00955$:
	lcall _ak820_osl_within
	jnc 00957$
	lcall _ak820_settings_oneshot_toggle
	mov b,dpl
	mov dptr,#_ak820_osl_previous
	mov a,r2
	movx @dptr,a
	inc dptr
	movx a,@dptr
	cjne a,#100,00958$
	sjmp 00956$
00958$:
	inc a
	movx @dptr,a
00956$:
	cjne a,b,00957$
	anl a,#0xfe
	jz 00957$
	clr a
	movx @dptr,a
	setb _os_layer_locked
00949$:
	ret
00957$:
	ljmp _ak820_osl_stamp
; While a generated key is down the normal pending timeout is inactive.
; Use its 32-bit timestamp for the press and replace it on a queued tap.
; function ak820_osl_stamp
_ak820_osl_stamp:
	mov dptr,#_os_layer_time
; function ak820_generated_stamp
_ak820_generated_stamp:
	push dpl
	push dph
	lcall _timer_read32
	lcall	_ak820_outline_0191
	mov r4,a
	pop dph
	pop dpl
	lcall	_ak820_outline_0168
	mov a,b
	movx @dptr,a
	inc dptr
	mov a,r4
	movx @dptr,a
	ret
; R2:R3 survive all callees. A large elapsed value is never a tap.
; function ak820_osl_within
_ak820_osl_within:
	mov dptr,#_os_layer_time
; function ak820_generated_within
_ak820_generated_within:
	movx a,@dptr
	mov r4,a
	inc dptr
	movx a,@dptr
	mov r5,a
	inc dptr
	movx a,@dptr
	mov b,a
	inc dptr
	movx a,@dptr
	mov dpl,r4
	mov dph,r5
	lcall _timer_elapsed32
	orl a,b
	jnz 00960$
	mov r6,dpl
	mov r7,dph
	lcall _ak820_settings_tapping_term
	clr c
	mov a,r6
	subb a,dpl
	mov a,r7
	subb a,dph
	jnc 00961$
	mov a,r3
	jz 00961$
	lcall _ak820_settings_quick_tap_term
	clr c
	mov a,r6
	subb a,dpl
	mov a,r7
	subb a,dph
	ret
00960$:
	clr c
00961$:
	ret
; Nine disjoint owners, one per Tap Dance slot and one active Combo.
; Each has a byte for state and four for its own 32-bit press time.
; State is zero for idle, 80 for a used hold, otherwise the tap count.
; The slot array and its last byte are on the same checked XDATA page.
; R0 = address low, R1 = modifier mask, R2 = action ID, R3 = down.
; function ak820_engine_slot
_ak820_engine_slot:
	mov a,r2
	anl a,#15
	jnb acc.3,00701$
	mov a,#8
00701$:
	mov b,#5
	mul ab
	add a,#(_ak820_osm_slots)
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,a
	ret
; function ak820_osm_edge
_ak820_osm_edge:
	lcall _ak820_engine_slot
; function ak820_osm_mask
_ak820_osm_mask:
	mov r0,a
	mov a,r4
	anl a,#15
	mov r1,a
	mov a,r4
	jnb acc.4,00702$
	mov a,r1
	swap a
	mov r1,a
00702$:
	mov a,r3
	jz	_ak820_exit_017
; Reuse nearby direct.
00703$:
	mov dptr,#_locked_mods
	movx a,@dptr
	mov r5,a
	anl a,r1
	jz 00704$
; Unlock only the selected bits and ignore this owner's later release.
	mov r1,a
	xrl a,r5
	movx @dptr,a
	mov dptr,#_ak820_osm_previous
	clr a
	movx @dptr,a
	mov dpl,r1
	ljmp _unregister_mods
00704$:
	mov r5,#0x80
	jb _os_disabled,00710$
	mov dptr,#_ak820_oneshot_target
	movx a,@dptr
	inc a
	jnz 00710$
	setb _ak820_osm_unmarked
	mov dptr,#_ak820_osm_previous
	movx a,@dptr
	xrl a,r2
	jnz 00707$
	inc dptr
	movx a,@dptr
	xrl a,r1
	jnz 00707$
	mov dptr,#_ak820_oneshot_mods
	movx a,@dptr
	anl a,r1
	xrl a,r1
	jnz 00707$
	mov dptr,#_ak820_oneshot_time
	lcall _ak820_generated_within
	jnc 00707$
	mov dptr,#(_ak820_osm_previous + 2)
	movx a,@dptr
	cjne a,#100,00708$
	sjmp 00709$
00707$:
	clr a
00708$:
	inc a
00709$:
	mov r5,a
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,r0
	inc dptr
	lcall _ak820_generated_stamp
00710$:
	mov dptr,#_ak820_osm_previous
	clr a
	movx @dptr,a
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,r0
	mov a,r5
	movx @dptr,a
	mov dpl,r1
	ljmp _register_mods
; function ak820_osm_release
_ak820_osm_release:
_ak820_exit_017 = .
	mov dph,#(_ak820_osm_slots >> 8)
	mov dpl,r0
	movx a,@dptr
	jz 00720$
	mov r0,a
	clr a
	movx @dptr,a
	mov a,r0
	jb acc.7,00719$
	inc dptr
	lcall _ak820_generated_within
	jnc 00719$
; Transfer one reference per bit into the queue or lock. A released
; owner never acquires an extra reference for an already queued bit.
	mov dptr,#_ak820_osm_previous
	mov a,r2
	movx @dptr,a
	inc dptr
	mov a,r1
	movx @dptr,a
	inc dptr
	mov a,r0
	movx @dptr,a
	mov dptr,#_locked_mods
	movx a,@dptr
	mov r5,a
	mov dptr,#_ak820_oneshot_mods
	movx a,@dptr
	mov r6,a
	orl a,r5
	cpl a
	anl a,r1
	mov r7,a
	mov a,r0
	anl a,#0xfe
	jz 00717$
	lcall _ak820_settings_oneshot_toggle
	mov a,dpl
	xrl a,r0
	jnz 00717$
	mov dptr,#_locked_mods
	mov a,r1
	orl a,r5
	movx @dptr,a
	mov a,r1
	cpl a
	anl a,r6
	sjmp 00718$
00717$:
	mov a,r5
	cpl a
	anl a,r1
	orl a,r6
00718$:
	mov dptr,#_ak820_oneshot_mods
	movx @dptr,a
	mov dptr,#_ak820_oneshot_time
	lcall _ak820_generated_stamp
	mov dpl,r7
	push ar1
	lcall _add_owned_mods
	pop ar1
00719$:
	mov dpl,r1
	ljmp _unregister_mods
00720$:
	ret
; Each consuming press retires the series and marks outstanding holds.
; Called from disable as well. Cancellation drops all owners instead.
; function ak820_osm_use
_ak820_osm_use:
	jbc _ak820_osm_unmarked,00722$
	ret
00722$:
	mov r1,#0x80
	ljmp _ak820_osm_mark
; function ak820_osm_cancel
_ak820_osm_cancel:
	clr _ak820_osm_unmarked
	mov r1,#0
; function ak820_osm_mark
_ak820_osm_mark:
	mov dptr,#_ak820_osm_previous
	clr a
	movx @dptr,a
	mov dptr,#_ak820_osm_slots
	mov r0,#9
00725$:
	movx a,@dptr
	jz 00726$
	mov a,r1
	movx @dptr,a
00726$:
	mov a,#5
	add a,dpl
	mov dpl,a
	djnz r0,00725$
	ret
;	 function ak820_tapping_cancel
_ak820_tapping_cancel:
 mov dptr,#_ak820_sc_last
 clr a
 movx @dptr,a
	clr _ak820_tt_series
	lcall _ak820_osm_cancel
	mov dptr,#_ak820_osl_previous
	clr a
	movx @dptr,a
;	keyboards/ajazz/ak820/ak820_tapping.c:1307: pending = NONE;
	mov	_pending,#0xff
;	keyboards/ajazz/ak820/ak820_tapping.c:1309: recent = os_layer_source = retro = NONE;
	lcall	_ak820_outline_0172
; @replace 3356 10
;	 function oneshot_use_held
;	-----------------------------------------
_oneshot_use_held:
;	keyboards/ajazz/ak820/ak820_tapping.c:1354: if (!oneshot_unmarked) return;
	jnb	_oneshot_unmarked,_ak820_exit_025
; Reuse nearby return.
00102$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1355: oneshot_unmarked = false;
;	assignBit
	clr	_oneshot_unmarked
; @replace 3383 8
	inc	r7
	sjmp	00107$
00109$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1360: }
_ak820_exit_025 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_oneshot_process'
;------------------------------------------------------------
; @replace 3405 19
	mov	dptr,#_ak820_oneshot_process_code_10000_816
	lcall	_ak820_outline_0127
;	keyboards/ajazz/ak820/ak820_tapping.c:1364: if (!oneshot_unmarked && !ak820_oneshot_mods && !ak820_os_layer &&
	jb	_oneshot_unmarked,00102$
	jb _ak820_osm_unmarked,00102$
	lcall	_ak820_outline_0189
	jnz	00102$
	mov	dptr,#_ak820_os_layer
	movx	a,@dptr
	jnz	00102$
;	keyboards/ajazz/ak820/ak820_tapping.c:1365: (code & 0xffe0) != QK_ONE_SHOT_MOD) return true;
	cjne	r7,#0x52,00362$
	mov	dptr,#_ak820_oneshot_process_code_10000_816
	lcall	_ak820_outline_0066
	anl	ar6,#0xe0
	cjne	r6,#0xa0,00362$
	sjmp	00102$
00362$:
	setb	c
	ret
; @replace 3442 9
	mov	r5,a
	inc	dptr
	lcall	_ak820_outline_0211
	cjne	r3,#0x7e,00110$
	mov	a,r5
	add	a,#0xff - 0x02
	jc	00110$
;	free result
; @replace 3453 21
00110$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1372: if (code >= QK_COMBO_ON && code <= QK_COMBO_TOGGLE) return true;
	mov	dptr,#_ak820_oneshot_process_code_10000_816
	lcall	_ak820_outline_0110
	cjne r6,#0x7c,00113$
	mov a,r5
	add a,#-0x50
	add a,#-3
	jc 00113$
	setb c
	ret
00113$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1376: if (!ak820_gui_process(code, false)) return true;
	mov	dptr,#_ak820_oneshot_process_code_10000_816
; @replace 3492 41
	setb	c
	ret
00116$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1378: if ((code >> 8) == 0x52 && ((uint8_t)code & 0xe0) == 0xa0) {
	cjne r4,#0x52,00373$
	mov a,r3
	anl a,#0xe0
	cjne a,#0xa0,00373$
	sjmp 00374$
00373$:
	ljmp 00137$
00374$:
	mov dptr,#_ak820_osm_previous
	clr a
	movx @dptr,a
;	keyboards/ajazz/ak820/ak820_tapping.c:1379: mods = code & 15;
	mov a,r3
	anl a,#15
	mov r2,a
	mov dptr,#_ak820_oneshot_process_mods_10000_817
;	keyboards/ajazz/ak820/ak820_tapping.c:1380: if (code & 16) mods <<= 4;
	mov a,r3
	mov c,acc.4
	mov a,r2
	jnc 00118$
	swap a
00118$:
	movx @dptr,a
;	keyboards/ajazz/ak820/ak820_tapping.c:1381: if (pressed) {
	mov	dptr,#_ak820_oneshot_process_PARM_3
	movx	a,@dptr
	jz	_ak820_exit_018
; Reuse nearby direct.
00376$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1383: if (locked_mods & mods) {
	mov	dptr,#_locked_mods
	movx	a,@dptr
; @replace 3605 12
	lcall	_register_mods
	ljmp	00135$
00134$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1405: } else if (source_state_get(id) & SOURCE_ONESHOT) {
_ak820_exit_018 = .
	mov	a,r7
	lcall	_ak820_outline_0016
	jnb	acc.3,_ak820_exit_019
; Reuse nearby direct.
00381$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1408: ak820_source_state[id] = state & ~(SOURCE_ONESHOT | SOURCE_ONESHOT_USED);
	mov	a,#0xe7
	anl	a,r2
; @replace 3682 47
	mov	dpl,a
	lcall	_unregister_mods
00135$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1425: return false;
_ak820_exit_019 = .
	clr	c
	ret
00137$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1427: if (pressed && code > KC_TRANSPARENT &&
	mov dptr,#_ak820_oneshot_process_PARM_3
	movx a,@dptr
	jz 00148$
	mov a,r6
	jnz 00153$
	mov a,r5
	anl a,#0xfe
	jz 00148$
	anl a,#0xf8
	cjne a,#0xe0,00147$
	sjmp 00148$
00153$:
	cjne r6,#0x52,00147$
	mov a,r5
	add a,#0x20
	jnc 00148$
00147$:
;	keyboards/ajazz/ak820/ak820_tapping.c:1431: if (ak820_os_layer && !os_layer_locked) {
	mov	dptr,#_ak820_os_layer
	movx	a,@dptr
; @replace 3741 20
;	keyboards/ajazz/ak820/ak820_tapping.c:1433: else os_layer_used = true;
;	assignBit
	setb	_os_layer_used
00143$:
	lcall _ak820_osm_use
;	keyboards/ajazz/ak820/ak820_tapping.c:1436: oneshot_use_held();
	push	ar7
	lcall	_oneshot_use_held
	pop	ar7
;	keyboards/ajazz/ak820/ak820_tapping.c:1437: if (ak820_oneshot_mods) {
	lcall	_ak820_outline_0189
	jz	00148$
;	keyboards/ajazz/ak820/ak820_tapping.c:1438: ak820_oneshot_consumed = ak820_oneshot_mods;
	mov	dptr,#_ak820_oneshot_consumed
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_tapping.c:1439: ak820_oneshot_target = id;
	mov	dptr,#_ak820_oneshot_target
	mov	a,r7
; @replace 3907 4
	.globl _ak820_outline_0201
	.globl _ak820_outline_0207
	.globl _ak820_outline_0209
	.globl _ak820_outline_0211
	.globl _ak820_osl_previous
	.globl _layer_state_set
	.globl _ak820_osm_previous
	.globl _ak820_osm_slots
	.globl _ak820_tt_series
	.globl _ak820_tt_history
	.globl _ak820_tt_held
	.globl _ak820_locked
	.globl _layer_xor
	.globl _ak820_settings_tapping_toggle
	.globl _get_tri_layer_lower_layer
	.globl _get_tri_layer_upper_layer
	.globl _ak820_grave_choice
	.globl _register_code
	.globl _unregister_code
	.globl _ak820_generated_leader
	.globl _ak820_generated_cm
	.globl _ak820_caps_word_select
	.globl _caps_word_shift_cancel

	.globl _ak820_sc_last
	.globl _tap_code
	.area AK820LOW (CODE)
_ak820_cadet_masks:
 .db #1,#16,#2,#32,#4,#64,#32
	.area CSEG (CODE)
; Only the latest uninterrupted Space Cadet owner can generate a tap.
; Other held owners still release the modifier captured by their TD or
; Combo engine. A used OSM marker also survives the ordinary consume pass.
; function ak820_generated_sc
_ak820_generated_sc:
 mov a,r4
 add a,#-24
 mov r0,a
 mov dptr,#_ak820_cadet_masks
 movc a,@a+dptr
 mov r1,a
 lcall _ak820_engine_slot
 mov r5,a
 mov a,r3
 jz 00412$
 mov a,#0x80
 movx @dptr,a
 inc dptr
 mov ar0,r2
 lcall _ak820_generated_stamp
 mov dptr,#_ak820_sc_last
 mov a,r0
 movx @dptr,a
 mov dpl,r1
 ljmp _register_mods
00412$:
 movx a,@dptr
 jz 00419$
 clr a
 movx @dptr,a
 mov dptr,#_ak820_sc_last
 movx a,@dptr
 xrl a,r2
 jnz 00418$
 movx @dptr,a
 mov dph,#(_ak820_osm_slots >> 8)
 mov dpl,r5
 inc dptr
 lcall _ak820_generated_within
 jnc 00418$
; Shift + parenthesis keeps its original reference through the tap.
 mov a,r0
 anl a,#0xfe
 cjne a,#2,00413$
 mov a,r0
 sjmp 00415$
00413$:
 push ar0
 mov dpl,r1
 lcall _unregister_mods
 pop acc
 cjne a,#6,00414$
 mov dpl,#0x28
 ljmp _tap_code
00414$:
 push acc
 mov dpl,#2
 jnb acc.0,00417$
 mov dpl,#0x20
00417$:
 lcall _register_mods
 pop acc
00415$:
 anl a,#1
 add a,#0x26
 mov dpl,a
 mov r1,#2
 jnb acc.0,00416$
 mov r1,#0x20
00416$:
 push ar1
 lcall _tap_code
 pop ar1
00418$:
 mov dpl,r1
 ljmp _unregister_mods
00419$:
 ret

	.globl _ak820_osl_edge
	.globl _save_default_layer

 .globl _ak820_macro_unlock
 .globl _ak820_aux_control
 .area AK820LOW (CODE)
; The only macro interpreter runs synchronously. A TT press that opened
; a locked layer consumes its own release. Never borrow a TD or Combo slot.
; function ak820_macro_tt
_ak820_macro_tt::
 mov a,r3
 jz 00771$
 clr _ak820_macro_unlock
 mov dptr,#_ak820_locked
 movx a,@dptr
 anl a,r4
 jz 00772$
 setb _ak820_macro_unlock
 clr _ak820_tt_series
 mov dpl,r4
 ljmp _toggle_lock
00771$:
 jb _ak820_macro_unlock,00773$
00772$:
 ljmp _ak820_generated_tt
00773$:
 ret
 .area CSEG (CODE)

 .area CSEG (CODE)
; A paired macro tap retires the TT series before borrowing its history.
; This slot is live only from down to up in one synchronous interpreter.
; The intervening delay cannot run a foreground keypress or another macro.
; TT holds use a separate mask, even after their tap sequence is retired.
; function ak820_macro_osm
_ak820_macro_osm::
 clr _ak820_tt_series
 mov dptr,#_ak820_tt_history
 mov a,r3
 jz 00783$
 clr a
 movx @dptr,a
00783$:
 mov a,dpl
 ljmp _ak820_osm_mask
