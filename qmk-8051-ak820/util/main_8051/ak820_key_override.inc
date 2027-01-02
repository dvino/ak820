; @module ak820_key_override.asm
; @before 69b75581dffc0fd9e330a6df592f30d7af095cd1c007774083af61dd692f5e11
; @after 7b71d0dd5919d182cba192627dd7f7c51d0e185457f9291906f303bc374891df
; @replace 528 10
;--------------------------------------------------------
; internal ram data
;--------------------------------------------------------
	.area DSEG    (DATA)
_ak820_override_extra::
	.ds 1
_ak820_override_next::
	.ds 1
;--------------------------------------------------------
; overlayable items in internal ram
;--------------------------------------------------------
;--------------------------------------------------------
; @replace 552 9
_blocked:
	.ds 1
_hidden:
	.ds 1
_ak820_override_rows:
	.ds 1
_ak820_override_report_due::
	.ds 1
;--------------------------------------------------------
; @replace 911 8
;	-----------------------------------------
;	 function ak820_key_override_cancel
;	-----------------------------------------
_ak820_key_override_cancel:
	mov	a,_ak820_override_extra
	jz	00929$
	setb	_ak820_override_report_due
00929$:
;	keyboards/ajazz/ak820/ak820_key_override.c:164: ak820_override_source = active = NONE;
	lcall	_ak820_outline_0171
	mov	dptr,#_ak820_override_source
	movx	@dptr,a
; @replace 936 8
;	-----------------------------------------
;	 function ak820_key_override_storage_fault
;	-----------------------------------------
_ak820_key_override_storage_fault:
	clr	_ak820_override_rows
;	keyboards/ajazz/ak820/ak820_key_override.c:177: if (ak820_override_source != NONE) ak820_override_report_due = true;
	mov	dptr,#_ak820_override_source
	movx	a,@dptr
	mov	r7,a
; @replace 977 8
;	-----------------------------------------
;	 function ak820_key_override_reload
;	-----------------------------------------
_ak820_key_override_reload:
	clr	_ak820_override_rows
;	keyboards/ajazz/ak820/ak820_key_override.c:184: ak820_key_override_cancel();
	lcall	_ak820_key_override_cancel
;	keyboards/ajazz/ak820/ak820_key_override.c:185: for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
	mov	r7,#0x00
; @replace 1028 8
	anl	a,#0x3f
	jz	00108$
	mov	dptr,#_ak820_key_override_reload_row_30000_660
	movx	a,@dptr
	jz	00108$
	setb	_ak820_override_rows
	lcall	_ak820_outline_0147
00108$:
;	keyboards/ajazz/ak820/ak820_key_override.c:185: for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
	inc	r7
; @replace 1167 8
	mov dpl,a
	lcall _eligible
	jc 00003$
	lcall _deactivate
	setb _ak820_override_report_due
	pop b
	sjmp 00001$
00003$:
	pop b
; @replace 1214 33
	mov	r5,a
;	keyboards/ajazz/ak820/ak820_key_override.c:370: if (key >= QK_KEY_OVERRIDE_TOGGLE && key <= QK_KEY_OVERRIDE_OFF) {
	mov	ar2,r4
	mov	ar3,r5
	cjne	r3,#0x7c,00112$
	mov	a,r2
	add	a,#-0x5d
	add	a,#-3
	jc	00112$
;	keyboards/ajazz/ak820/ak820_key_override.c:371: if (record->event.pressed) {
	lcall	_ak820_outline_0002
	jz	00110$
;	keyboards/ajazz/ak820/ak820_key_override.c:372: if (key == QK_KEY_OVERRIDE_ON) enabled = true;
	cjne	r2,#0x5e,00105$
;	assignBit
	setb	_enabled
	sjmp	00106$
00105$:
;	keyboards/ajazz/ak820/ak820_key_override.c:373: else if (key == QK_KEY_OVERRIDE_OFF) enabled = false;
	cjne	r2,#0x5f,00102$
;	assignBit
	clr	_enabled
	sjmp	00106$
00102$:
; @replace 1256 54
;	keyboards/ajazz/ak820/ak820_key_override.c:377: return false;
	clr	c
	ret
00112$:
; R6:R7 still points at this record after the key load. Source decoding
; preserves all bank registers. Read the edge once, before any callbacks.
	mov	ar0,r6
	mov	ar1,r7
	lcall	_ak820_outline_0185
	lcall	_ak820_tapping_source_ptr
	mov	r1,dpl
	cjne	r1,#0xff,00115$
	setb	c
	ret
00115$:
	mov	a,#5
	add	a,r6
	mov	r6,a
	clr	a
	addc	a,r7
	mov	r7,a
	lcall	_ak820_outline_0092
	mov	r5,a
	mov	dptr,#_ak820_override_source
	movx	a,@dptr
	cjne	a,ar1,00119$
	mov	a,r5
	jnz	00117$
	lcall	_ak820_key_override_cancel
00117$:
	clr	c
	ret
00119$:
	mov	a,r5
	jnz	00121$
	setb	c
	ret
00121$:
; @replace 1318 21
	lcall	_ak820_outline_0069
	clr	a
	movc	a,@a+dptr
	jb	acc.5,00123$
	mov	a,r2
	anl	a,#0xf8
	xrl	a,#0xe0
	orl	a,r3
	jz	00123$
00122$:
	setb	_ak820_override_report_due
;	keyboards/ajazz/ak820/ak820_key_override.c:395: deactivate(); blocked = true;
	lcall	_deactivate
;	assignBit
	setb	_blocked
; @replace 1342 20
	movx	a,@dptr
	mov	r7,a
	cjne	r7,#0xff,00127$
	jnb	_enabled,00127$
	jnb	_ak820_override_rows,00127$
; Only validated triggers enter the table. A nonzero byte can match one,
; higher keycodes must never match by their low byte alone.
	mov	a,r3
	jnz	00127$
	mov	a,r2
	jnz	00177$
00127$:
	setb	c
;	keyboards/ajazz/ak820/ak820_key_override.c:398: for (uint8_t i = 0; i < VIAL_KEY_OVERRIDE_ENTRIES; ++i) {
	ret
