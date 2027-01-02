; @module ak820_tap_dance.asm
; @before 0ae6e41c3516de5601027ca6c8c5e8559d70dfede8f924392712e54d8eb968bd
; @after bb6e0812eb63bf38ebd443acfb8d73c12cdecc5fb4220c570c6ed3fac4d2f75a
; @replace 856 14
	lcall	_ak820_outline_0066
	mov	a,#0x08
	lcall	_ak820_outline_0069
	lcall	_ak820_outline_0076
; The low byte cannot exceed 0xff. The high bit of the high
; byte alone distinguishes 32767 from 32768 and above.
; Keep the existing register proof coordinates below.
	mov a,r5
	jnb acc.7,00102$
;
;	free result
	clr	c
	ret
00102$:
; @replace 898 19
	jnc	00105$
	mov	a,#0x06
	lcall	_ak820_outline_0069
	lcall	_ak820_outline_0011
	ljmp _ak820_output_valid
00105$:
; An earlier JNC has carry clear. The fourth call returns the result in carry.
;	keyboards/ajazz/ak820/ak820_tap_dance.c:60: }
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'td_prepare'
; @replace 918 10
;id            Allocated with name '_td_prepare_id_10000_640'
;------------------------------------------------------------
;	keyboards/ajazz/ak820/ak820_tap_dance.c:63: static void td_prepare(void) {
;	-----------------------------------------
;	-----------------------------------------
; TD has one slot per action. The pointer remains stable even on the last
; release, which retires the slot before dispatch. Take its index now.
; function ak820_dance_dispatch
_ak820_dance_dispatch:
	mov dptr,#_td_work
	movx a,@dptr
	clr c
	subb a,#_td_slots
	rr a
	rr a
	orl a,#0xd0
	mov dptr,#_td_record
	ljmp _ak820_generated_dispatch
;	 function td_prepare
_td_prepare:
;	keyboards/ajazz/ak820/ak820_tap_dance.c:64: uint8_t id = td_work->source;
	mov	dptr,#_td_work
	lcall	_ak820_outline_0011
; @replace 1004 10
	mov r3,dpl
	mov dptr,#_td_wait
	lcall	_ak820_outline_0095
	orl a,r0
	jz	_ak820_exit_013
; Reuse nearby stub.
00951$:
	mov dptr,#_td_work
	mov a,r0
	movx @dptr,a
; @replace 1040 8
	inc dptr
	clr a
	movx @dptr,a
	dec _td_count
_ak820_exit_013 = .
	sjmp 00959$
00954$:
	mov a,r3
	mov r3,#2
; @replace 1117 10
	mov	dptr,#_td_finish_reason_10000_646
	movx	a,@dptr
	mov	dpl,a
	lcall	_td_resolve
	jnc	_ak820_exit_015
; Reuse nearby return.
00104$:
;	keyboards/ajazz/ak820/ak820_tap_dance.c:243: ak820_td_invoking = true;
	mov	dptr,#_ak820_td_invoking
	mov	a,#0x01
; @replace 1170 10
	rlc	a
	lcall	_ak820_outline_0165
;	keyboards/ajazz/ak820/ak820_tap_dance.c:254: if (td_record.keycode) process_record(&td_record);
	jz	00113$
	lcall	_ak820_dance_dispatch
00113$:
;	keyboards/ajazz/ak820/ak820_tap_dance.c:255: if (!td_work->state) goto done;
	lcall	_ak820_outline_0048
	jz	00119$
; @replace 1196 8
	mov	dptr,#_ak820_td_invoking
	clr	a
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_tap_dance.c:263: }
_ak820_exit_015 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'ak820_tap_dance_task'
;------------------------------------------------------------
; @replace 1388 10
	clr	a
	lcall	_ak820_outline_0165
;	keyboards/ajazz/ak820/ak820_tap_dance.c:338: if (td_record.keycode) process_record(&td_record);
	jz	00118$
	lcall	_ak820_dance_dispatch
00118$:
;	keyboards/ajazz/ak820/ak820_tap_dance.c:340: return false;
	clr	c
	ret
; @replace 1426 9
	movx	a,@dptr
	mov	r6,a
	mov	r7,#0x00
	cjne	r6,#0x57,00252$
	sjmp	00102$
00252$:
	setb	c
	ret
; @replace 1561 10
	mov	r7,a
;	keyboards/ajazz/ak820/ak820_tap_dance.c:358: if (index >= VIAL_TAP_DANCE_ENTRIES || (slot->state && slot->source != id)) goto suppress;
	cjne	r6,#0x08,00268$
00268$:
	jnc	_ak820_exit_014
; Reuse nearby stub.
00269$:
	mov	a,#0x03
	add	a, r4
	mov	r2,a
; @replace 1581 8
	movx	a,@dptr
	cjne	a,ar5,00271$
	sjmp	00272$
00271$:
_ak820_exit_014 = .
	ljmp	00129$
00272$:
00119$:
;	keyboards/ajazz/ak820/ak820_tap_dance.c:359: if (!slot->state) {
; @replace 1763 4
	.globl _ak820_outline_0187
	.globl _ak820_outline_0211
	.globl _ak820_outline_0092
_ak820_outline_0092 = _ak820_outline_0048 + 15
	.globl _ak820_generated_dispatch
