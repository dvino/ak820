; @module keyboards/ajazz/ak820/ak820_rgb.asm
; @before 4d00727bf6f5c4d1e4c55efbd6b3394b45660d60aa50ab3099d4e9bbc94bfee6
; @after d722edbebf90390d0a9df67bc5a1ea9b0699e4a8e7dd42998d26623dbd0c40b4
; @replace 709 18
	anl	a,#0xfc
	ret

	.area CSEG (CODE)
; function ak820_outline_0195
_ak820_outline_0195:
	mov	dptr,#(_rgb_matrix_config+0x0004)
	movx	a,@dptr
; @replace 800 8
	movx @dptr,a
	inc dptr
	mov a,dpl
	cjne a,#<(_reactive_age + 82),00931$
_ak820_exit_027 = .
	ret
;	keyboards/ajazz/ak820/ak820_rgb.c:88: }
;	naked function: no epilogue.
;------------------------------------------------------------
; @replace 821 10
	lcall	_ak820_outline_0068
;	keyboards/ajazz/ak820/ak820_rgb.c:99: if (!ticks) return;
	mov	r7,a
	orl	a,r6
	jz	_ak820_exit_027
; Reuse nearby return.
00102$:
;	keyboards/ajazz/ak820/ak820_rgb.c:100: reactive_at += ticks << 4;
	mov	ar4,r6
	mov	a,r7
; @replace 849 19
	addc	a, r3
	inc	dptr
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_rgb.c:101: fade_reactive(ticks > 255 ? 255 : (uint8_t)ticks);
 ; Saturate the unsigned number of ticks in R7:R6 to one byte.
 mov a,r7
 jz 00105$
 mov r6,#0xff
00105$:
 mov dpl,r6
;	keyboards/ajazz/ak820/ak820_rgb.c:102: }
	ljmp	_fade_reactive
;------------------------------------------------------------
;Allocation info for local variables in function 'add_sat'
; @replace 1052 25
;	-----------------------------------------
;	 function rgb_matrix_set_color_all
;	-----------------------------------------
_rgb_matrix_set_color_all:
	mov	r2,dpl
	mov	dptr,#_rgb_matrix_set_color_all_PARM_2
	ljmp	_ak820_led_fill
;------------------------------------------------------------
;Allocation info for local variables in function 'breathing_cie'
;------------------------------------------------------------
;value         Allocated with name '_breathing_cie_value_10000_300'
; @replace 1167 8
	mov	dptr,#_ak820_direct_state
	movx	a,@dptr
	mov	r7,a
	cjne	r7,#0x04,00107$
_ak820_exit_026 = .
	ret
00107$:
;	keyboards/ajazz/ak820/ak820_rgb.c:232: if (ak820_direct_state == AK820_DIRECT_RENDER) {
	mov	dptr,#_ak820_direct_state
; @replace 1207 10
	lcall	_ak820_outline_0104
	subb	a,#0x10
	mov	a,r7
	subb	a,#0x00
	jc	_ak820_exit_026
; Reuse nearby return.
00117$:
;	keyboards/ajazz/ak820/ak820_rgb.c:244: frame_at = timer_read();
	lcall	_timer_read
	lcall	_ak820_outline_0088
; @replace 1273 9
	mov	_frame_val,a
;	keyboards/ajazz/ak820/ak820_rgb.c:251: frame_flags = rgb_matrix_config.flags;
	mov	dptr,#(_rgb_matrix_config + 0x0005)
	movx	a,@dptr
; Snapshot layers 1..5 in frame_flags[7:3]. The keylight flag remains in bit 2.
; A zero mode already accounts for suspend and disabled effects. In Direct mode
; the computer owns the palette. Do not mix the unlock animation with hints.
	anl	a,#4
	mov	_frame_flags,a
	jz	00960$
	mov	a,_frame_mode
	jnz	00964$
	mov	_frame_flags,a
	sjmp	00119$
00964$:
	cjne	a,#5,00961$
	sjmp	00119$
00961$:
	jb	_vial_unlock_in_progress,00960$
	lcall	_ak820_active_layers
	anl	a,#0x3e
	jz	00960$
	rl	a
	rl	a
	orl	_frame_flags,a
	mov	a,_frame_val
	rr	a
	rr	a
	rr	a
	anl	a,#0x1f
	mov	dptr,#_CIE1931_CURVE
	movc	a,@a+dptr
	mov	_frame_val,a
	sjmp	00119$
00960$:
;	keyboards/ajazz/ak820/ak820_rgb.c:252: if (frame_mode == RGB_MATRIX_BREATHING) {
	mov	a,#0x02
	cjne	a,_frame_mode,00119$
;	keyboards/ajazz/ak820/ak820_rgb.c:253: frame_val = ((uint16_t)frame_val * ak820_breathing_wave(frame_phase - 64)) >> 8;
; @replace 1362 25
	movx	@dptr,a
	ljmp	00142$
00141$:
;	keyboards/ajazz/ak820/ak820_rgb.c:278: if (!frame_mode || !(LED_FLAG_KEYLIGHT & frame_flags)) {
	mov	a,_frame_flags
	jnz	00137$
00136$:
	clr	a
	mov	r2,a
	mov	r3,a
	mov	r4,a
	ljmp	00980$
00137$:
; LED index 0..81 maps to a slot 0..127. Start at the highest layer.
; R3 is the low byte, R4 the high byte of the physical keymap address.
	anl	a,#0xf8
	jz	00978$
	mov	r5,a
	mov	r6,_frame_val
	mov	dptr,#_ak820_rgb_slots
	mov	a,_led_index
	movc	a,@a+dptr
	rl	a
	add	a,#0x40
	mov	r3,a
	clr	a
	mov	r2,a
	addc	a,#0xdc
	mov	r4,a
; Compare a cached 64-byte page to the column within the 256-byte layer.
; RR twice moves the two low page bits into the top two positions.
; A mismatch leaves at least one of those bits set after XOR. It cannot
; match a keymap bank. R2 = 0 denotes no valid page. No page is loaded.
	jnb	_page_valid,00962$
	mov	a,r3
	anl	a,#0xc0
	mov	r2,a
	mov	dptr,#_cached_page
	movx	a,@dptr
	rr	a
	rr	a
	xrl	a,r2
	add	a,#0xd7
	mov	r2,a
00962$:
	mov	a,r5
	add	a,acc
	mov	r5,a
	jnc	00963$
; Each word starts on an even address, so both bytes share one page.
; Read the high byte into R7 and leave the low byte in A.
	mov	a,r4
	cjne	a,ar2,00965$
	mov	a,r3
	anl	a,#0x3f
	add	a,#_page_data
	mov	dpl,a
	clr	a
	addc	a,#(_page_data>>8)
	mov	dph,a
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	sjmp	00966$
00965$:
	mov	dpl,r3
	mov	dph,r4
	clr	a
	movc	a,@a+dptr
	mov	r7,a
	mov	a,#1
	movc	a,@a+dptr
00966$:
	cjne	r7,#0,00968$
	jz	00972$
	cjne	a,#1,00967$
00963$:
; A transparent assignment falls through. Dim inherited keys.
	dec	r4
	mov	a,r5
	jnz	00962$
	mov	a,r6
	rr	a
	rr	a
	rr	a
	anl	a,#0x1f
00972$:
	mov	r7,a
	mov	r6,a
	mov	r5,a
	sjmp	00973$
00967$:
; 00A5..00C2. For cyan R7 is already zero.
	add	a,#0x5b
	add	a,#0xe2
	jnc	00974$
	sjmp	00971$
00968$:
; 7800..7806 and 7820..7834 use the existing RGB color.
	cjne	r7,#0x78,00971$
	cjne a,#7,00981$
00981$:
	jc 00982$
	add	a,#0xe0
	add	a,#0xeb
	jc	00971$
00982$:
	mov	r6,#0
00971$:
	mov	r7,_frame_val
00974$:
	mov	r5,_frame_val
00973$:
	ljmp	00979$
00978$:
;	keyboards/ajazz/ak820/ak820_rgb.c:285: if (frame_mode <= RGB_MATRIX_CYCLE_ALL && (led_index & 7)) goto color_ready;
	mov	a,_frame_mode
	add	a,#0xff - 0x03
	jc	00125$
; @replace 1425 9
	mov	dptr,#_rgb_matrix_task_hsv_10000_305
	movx	a,@dptr
	mov	r7,a
	mov	a,_led_index
	mov	dptr,#_ak820_led_points
	movc	a,@a+dptr
	clr	c
	subb	a,_frame_phase
; @replace 1537 19
	mov	r6,a
	mov	dptr,#(_rgb_matrix_task_rgb_10000_305 + 0x0002)
	movx	a,@dptr
	mov	r5,a
; R7:R6:R5 contains the output of either the role or the existing effect.
00979$:
	mov	ar2,r7
	mov	ar3,r6
	mov	ar4,r5
00980$:
	mov	a,_led_index
	lcall	_ak820_led_by_index
00142$:
;	keyboards/ajazz/ak820/ak820_rgb.c:341: ++led_index;
	inc	_led_index
	ljmp	00143$
; @replace 2082 8
	.globl _ak820_outline_0144
	.globl _ak820_outline_0155
	.globl _ak820_outline_0176
	.globl _ak820_outline_0177
	.globl _ak820_outline_0195
	.globl _ak820_outline_0200
	.globl _ak820_outline_0212
	.globl _ak820_active_layers
	.globl _vial_unlock_in_progress
	.globl _page_valid
	.globl _page_data
	.globl _cached_page
	.globl _ak820_led_by_index
	.globl _ak820_led_fill
