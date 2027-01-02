; @module quantum/vialrgb.asm
; @before 014df1f8e52acd39a51df44b51f358051903ed0fc876a887a9e8c81e2a17219d
; @after 44673493b7450a210ea3f3e1b780d175b942d5b428eafcf1f0fce641e1b2285f
; @replace 562 18
	.globl _g_direct_mode_colors
; Relocated XDATA.
	.globl _ak820_direct_stage
; Relocated XDATA.
; Direct state follows gesture history.
	.globl _direct_generation
; Relocated XDATA.
	.globl _direct_id
; Relocated XDATA.
	.globl _direct_at
; Relocated XDATA.
; Direct state follows gesture history.
	.globl _direct_get_status_10000_275
; Relocated XDATA.
	.globl _get_supported_fixed_out_10000_320
; Relocated XDATA.
; @replace 667 20
	mov	dph,a
	ret

	.area CSEG (CODE)
; function ak820_outline_0134
_ak820_outline_0134:
	mov	r6,dpl
	mov	r7,dph
	ret

	.area CSEG (CODE)
; function ak820_outline_0078
; @replace 708 14
	mov	r7,a
	ret

	.area CSEG (CODE)
; function ak820_outline_0203
_ak820_outline_0203:
	mov	dpl,r4
	mov	dph,r3
	ret

; @replace 799 45
;	-----------------------------------------
;	 function direct_flags
;	-----------------------------------------
_direct_flags:
; Return flags in DPL. Also preserve R5..R7 for the Direct read and commit.
; The one-byte suspend getter uses A, C and DPL only.
	lcall	_rgb_matrix_get_suspend_state
	mov	a,dpl
	rl	a
	rl	a
	mov	b,a
	mov	dptr,#_rgb_matrix_config
	movx	a,@dptr
	anl	a,#3
	jz	00985$
	inc	b
00985$:
	movx	a,@dptr
	anl	a,#0xfc
	cjne	a,#20,00986$
	orl	b,#2
00986$:
	mov	dpl,b
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'direct_generation_matches'
;------------------------------------------------------------
; @replace 884 8
00103$:
;	quantum/vialrgb.c:76: return true;
	mov	dpl, #0x01
;	quantum/vialrgb.c:77: }
_ak820_exit_060 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'direct_get'
;------------------------------------------------------------
; @replace 911 20
	inc dptr
	movx	a,@dptr
	mov	r5,a
;	quantum/vialrgb.c:86: uint8_t status = AK820_DIRECT_OK;
;	quantum/vialrgb.c:87: if (cmd == ak820_direct_info) {
	cjne	r7,#0x45,00116$
;	quantum/vialrgb.c:90: for (uint8_t i = 0; i < sizeof(info); ++i) args[i] = info[i];
	mov	r4,#0x00
00119$:
	cjne	r4,#0x0c,00189$
00189$:
	jnc	_ak820_exit_060
; Reuse nearby return.
00190$:
	mov	a,r4
	add	a, #(_raw_buffer + 0x0002)
	mov	r2,a
; @replace 955 79
	movx	a,@dptr
	mov	dptr,#(_raw_buffer + 0x0004)
	movx	@dptr,a
;	quantum/vialrgb.c:96: args[3] = direct_id >> 8;
	mov	dptr,#(_direct_id + 1)
	movx	a,@dptr
	mov	dptr,#(_raw_buffer + 0x0005)
	movx	@dptr,a
;	quantum/vialrgb.c:97: args[8] = direct_flags();
	lcall	_direct_flags
; Raw HID 08 47. Only byte 11 equal to 01 opts in. A valid reply has tag 10.
; The two ordered XISEG bytes are checked at the final link.
	mov	a,dpl
	mov	dptr,#(_raw_buffer + 0x000a)
	movx	@dptr,a
	inc	dptr
	movx	a,@dptr
	cjne	a,#1,00997$
	lcall	_ak820_active_layers
	anl	a,#0x3f
	orl	a,#0x80
	mov	dptr,#(_raw_buffer + 11)
	movx	@dptr,a
00997$:
	ljmp	00114$
00113$:
; Direct read. First and count are in R6 and R5. Keep status in R7.
	mov	r7,#1
	mov	a,r5
	jz	00106$
	add	a,#0xf8
	jc	00106$
	mov	a,r6
	add	a,#0xae
	jc	00106$
	mov	a,r6
	add	a,r5
	add	a,#0xad
	jc	00106$
	mov	dpl,#2
	push	ar6
	push	ar5
	lcall	_direct_generation_matches
	mov	a,dpl
	pop	ar5
	pop	ar6
	mov	r7,#0
	jnz	00106$
	mov	r7,#3
00106$:
	mov	dptr,#(_raw_buffer + 2)
	mov	a,r7
	movx	@dptr,a
	inc	dptr
	mov	a,r6
	movx	@dptr,a
	inc	dptr
	mov	a,r5
	movx	@dptr,a
	lcall	_direct_flags
	mov	a,dpl
	mov	dptr,#(_raw_buffer + 5)
	movx	@dptr,a
;	quantum/vialrgb.c:103: if (!status) ak820_copy_bytes(args + 8, &g_direct_mode_colors[first], (uint8_t)(count * 3));
	mov	a,r7
	jnz	00114$
; @replace 1498 80
;	-----------------------------------------
;	 function get_supported_fixed
;	-----------------------------------------
_get_supported_fixed:
 lcall _ak820_outline_0085
 mov r4,a
 mov dptr,#(_raw_buffer+2)
 mov a,#0xff
 mov r6,#30
00840$:
 movx @dptr,a
 inc dptr
 djnz r6,00840$
 mov a,r4
 jnz 00843$
 mov r5,#2
 mov r6,#2
00841$:
 mov dptr,#_supported_modes
 mov a,r6
 movc a,@a+dptr
 mov r4,a
 clr c
 mov a,r7
 subb a,r4
 jnc 00842$
 mov a,r5
 lcall _ak820_outline_0050
 mov a,r4
 movx @dptr,a
 inc dptr
 clr a
 movx @dptr,a
 inc r5
 inc r5
00842$:
 inc r6
 inc r6
 cjne r6,#14,00841$
00843$:
 ret
;------------------------------------------------------------
;Allocation info for local variables in function 'get_supported'
;------------------------------------------------------------
;length        Allocated with name '_get_supported_PARM_2'
; @replace 1587 85
;	-----------------------------------------
;	 function qmk_id_to_vialrgb_id
;	-----------------------------------------
_qmk_id_to_vialrgb_id:
 mov r5,#13
 sjmp _ak820_mode_lookup
; function vialrgb_id_to_qmk_id
_vialrgb_id_to_qmk_id:
 mov r5,#12
_ak820_mode_lookup:
 mov a,dph
 jnz 00833$
 mov r6,dpl
 mov dptr,#_supported_modes
00831$:
 mov a,r5
 movc a,@a+dptr
 cjne a,ar6,00832$
 mov a,r5
 xrl a,#1
 movc a,@a+dptr
 mov dpl,a
 mov dph,#0
 ret
00832$:
 dec r5
 dec r5
 mov a,r5
 jnb acc.7,00831$
00833$:
 mov dptr,#0
 ret
;	 function get_mode
;	-----------------------------------------
_get_mode:
;	quantum/vialrgb.c:286: if (!rgb_matrix_is_enabled())
; @replace 1677 10
	ret
00102$:
;	quantum/vialrgb.c:288: return qmk_id_to_vialrgb_id(rgb_matrix_get_mode());
	lcall	_rgb_matrix_get_mode
	mov dph,#0
;	quantum/vialrgb.c:289: }
	ljmp	_qmk_id_to_vialrgb_id
;------------------------------------------------------------
;Allocation info for local variables in function 'set_mode'
; @replace 1751 8
	cjne	r7,#0x52,00177$
00177$:
	jc	00102$
00101$:
_ak820_exit_059 = .
	ret
00102$:
;	quantum/vialrgb.c:334: if (num_leds) {
	mov	a,r6
; @replace 1803 10
00111$:
	mov	ar4,r5
	dec	r5
	mov	a,r4
	jz	_ak820_exit_059
; Reuse nearby return.
00183$:
;	quantum/vialrgb.c:345: color->h = *args++;
	mov	ar3,r6
	mov	ar4,r7
; @replace 1989 49
	jc	00111$
00110$:
	ret
00111$:
; Only two LED positions differ from the physical row of their slot.
 mov a,r7
 mov dptr,#_ak820_rgb_slots
 movc a,@a+dptr
 mov r5,a
 anl a,#7
 mov dptr,#_ak820_geometry_yrows
 movc a,@a+dptr
 cjne r7,#13,00901$
 clr a
00901$:
 cjne r7,#71,00902$
 mov a,#51
00902$:
 mov r6,a
 mov a,r7
 mov dptr,#_ak820_led_points
 movc a,@a+dptr
 mov dptr,#(_raw_buffer+2)
 movx @dptr,a
 inc dptr
 mov a,r6
 movx @dptr,a
 inc dptr
 mov a,#4
 movx @dptr,a
 inc dptr
 mov a,r5
 lcall _ak820_outline_0176
 movx @dptr,a
 inc dptr
 mov a,r5
 anl a,#7
 movx @dptr,a
 ret
;------------------------------------------------------------
;Allocation info for local variables in function 'vialrgb_set_value'
;------------------------------------------------------------
;length        Allocated with name '_vialrgb_set_value_PARM_2'
; @replace 2186 9
	.globl _ak820_outline_0039
	.globl _ak820_outline_0050
	.globl _ak820_outline_0055
	.globl _ak820_outline_0058
	.globl _ak820_outline_0064
	.globl _ak820_outline_0066
	.globl _ak820_outline_0076
	.globl _ak820_outline_0078
; @replace 2197 17
	.globl _ak820_outline_0094
	.globl _ak820_outline_0104
	.globl _ak820_outline_0108
	.globl _ak820_outline_0113
	.globl _ak820_geometry_yrows
	.globl _ak820_outline_0119
	.globl _ak820_outline_0130
	.globl _ak820_outline_0131
	.globl _ak820_outline_0134
	.globl _ak820_outline_0138
	.globl _ak820_outline_0143
	.globl _ak820_outline_0144
	.globl _ak820_outline_0148
	.globl _ak820_outline_0167
	.globl _ak820_outline_0175
	.globl _ak820_outline_0176
	.globl _ak820_outline_0179
; @replace 2217 9
	.globl _ak820_outline_0210
	.globl _ak820_outline_0211

	.area XSEG (XDATA)
; A nested media or mouse release uses the old slot before keyboard publication.
_send_keyboard_report_report_bytes_10002_492::
	.ds 1
_ak820_combo_reload_bit_20000_663::
_ak820_dynamic_read_buffer_available_10000_535::
_ak820_extension_set_PARM_3::
_ak820_macro_write_PARM_3::
; @replace 2462 9
_repeat_invoke_PARM_2::
_save_default_layer_mask_10000_677::
_send_extra_report_10000_396::
_send_keyboard_bit_10000_388::
; Report length lives through extra HID release.
_set_last_record_PARM_2::
_set_oneshot_disable_10000_668::
_unit_PARM_2::
_unregister_code_code_10000_881::
; @replace 2538 10
_reactive_age::
	.ds 82
_leader_suppressed::
	.ds 16
_ak820_osl_previous::
	.ds 2
_ak820_combo_owner::
	.ds 1
_ak820_osm_previous::
	.ds 3
_ak820_osm_slots::
	.ds 45
_ak820_tt_history::
	.ds 7
_ak820_direct_state::
	.ds 1
_direct_coverage:
	.ds 1
_ak820_sc_last::
	.ds 1
	.globl _ak820_outline_0138
	.globl _ak820_outline_0203
	.globl _ak820_xtail_00021
_ak820_xtail_00021 = _ak820_outline_0203
	.globl _ak820_active_layers
	.globl _ak820_outline_0134
