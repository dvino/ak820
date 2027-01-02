; @module ak820_board.asm
; @before ba2c648ac9c71842583e715c95328beea17d419984702fce7395c23097ededf6
; @after 345139924ea983e07b053e2f3413b7d2fe0b52ded3ac8643900922d69692ec76
; @replace 1139 15
	mov r7,a
	mov dptr,#_ak820_set_slot_rgb_PARM_2
	movx a,@dptr
	mov r2,a
	inc dptr
	movx a,@dptr
	mov r3,a
	inc dptr
	movx a,@dptr
	mov r4,a
	mov a,r7
_ak820_led_store = .
	rl a
	add a,acc
	mov dpl,a
	clr a
; @replace 1179 46
;	-----------------------------------------
;	 function ak820_rgb_set_color
;	-----------------------------------------
_ak820_rgb_set_color:
; Preserve the public byte-index setter, including its out-of-range no-op.
	mov	a,dpl
	cjne	a,#82,00982$
00982$:
	jc	00983$
	ret
00983$:
	mov	r7,a
	mov	dptr,#_ak820_rgb_set_color_PARM_2
	movx	a,@dptr
	mov	r2,a
	inc	dptr
	movx	a,@dptr
	mov	r3,a
	inc	dptr
	movx	a,@dptr
	mov	r4,a
	mov	a,r7
; Internal entry takes A=index (0..81) and R2:R3:R4=RGB. The verified
; slot map only contains values below 128. Preserve R2..R5 across the loop.
; function ak820_led_by_index
_ak820_led_by_index::
	mov	dptr,#_ak820_rgb_slots
	movc	a,@a+dptr
	sjmp	_ak820_led_store
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_rgb_set_color_all'
;------------------------------------------------------------
;g             Allocated with name '_ak820_rgb_set_color_all_PARM_2'
; @replace 1230 43
;	-----------------------------------------
;	 function ak820_rgb_set_color_all
;	-----------------------------------------
_ak820_rgb_set_color_all:
	mov	r2,dpl
	mov	dptr,#_ak820_rgb_set_color_all_PARM_2
; Both fill entry points provide red in R2 and a pointer to green and blue.
; function ak820_led_fill
_ak820_led_fill::
	movx	a,@dptr
	mov	r3,a
	inc	dptr
	movx	a,@dptr
	mov	r4,a
	mov	r5,#0
00981$:
	mov	a,r5
	lcall	_ak820_led_by_index
	inc	r5
	cjne	r5,#82,00981$
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_copy_bytes'
;------------------------------------------------------------
; @replace 1530 9
	.db #0x51	; 81	'Q'
	.db #0xff	; 255
	.db #0xff	; 255
	.area CSEG    (CODE)
	.area AK820LOW (CODE)
_ak820_rgb_slots:
	.db #0x00	; 0
	.db #0x08	; 8
	.db #0x10	; 16
