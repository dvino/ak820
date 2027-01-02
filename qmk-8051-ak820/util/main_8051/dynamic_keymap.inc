; @module quantum/dynamic_keymap.asm
; @before e720d2fbca7ba2fc0d8eef976efbf5d5e8e2bf7f40baa13d24480a13799043ed
; @after f44bf25e8e529f2ae98cd7108be2fc9a6e67d6dc2ff4e074429beba632a46e83
; @replace 1604 8
	inc	r6
	sjmp	00109$
00111$:
;	quantum/dynamic_keymap.c:447: }
_ak820_exit_042 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'dynamic_keymap_reset'
;------------------------------------------------------------
; @replace 1621 10
_dynamic_keymap_reset:
;	quantum/dynamic_keymap.c:463: if (!ak820_nvm_ok()) return;
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jz	_ak820_exit_042
; Reuse nearby return.
00102$:
;	quantum/dynamic_keymap.c:464: clear_keyboard();
	lcall	_clear_keyboard
;	quantum/dynamic_keymap.c:465: eeprom_update_byte((uint8_t *)VIA_EEPROM_MAGIC_ADDR, 0xFF);
; @replace 1637 10
	lcall	_ak820_nvm_flush
;	quantum/dynamic_keymap.c:467: if (!ak820_nvm_ok()) return;
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jz	_ak820_exit_042
; Reuse nearby return.
00104$:
;	quantum/dynamic_keymap.c:473: bool vial_unlocked_prev = vial_unlocked;
	mov	dptr,#_dynamic_keymap_reset_vial_unlocked_prev_10001_526
	mov	c,_vial_unlocked
; @replace 1740 10
	lcall	_ak820_nvm_flush
;	quantum/dynamic_keymap.c:548: if (!ak820_nvm_ok()) return;
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jz	_ak820_exit_043
; Reuse nearby return.
00109$:
;	quantum/dynamic_keymap.c:552: eeconfig_update_default_layer(1);
	mov	dpl, #0x01
	lcall	_eeconfig_update_default_layer
; @replace 1767 8
;	quantum/dynamic_keymap.c:557: if (!ak820_nvm_ok()) return;
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jnz	00111$
_ak820_exit_043 = .
	ret
00111$:
;	quantum/dynamic_keymap.c:559: default_layer_set(1);
	mov	dpl, #0x01
; @replace 1813 11
	mov	a,#0x1c
	subb	a,r4
	clr	a
	subb	a,r5
	jc	_ak820_exit_043
;	free result
; Reuse nearby return.
00102$:
;	quantum/dynamic_keymap.c:578: if (offset < limit) {
	mov	dptr,#_ak820_dynamic_read_buffer_PARM_3
	lcall	_ak820_outline_0076
; @replace 1996 10
	movx	a,@dptr
	mov	(_dynamic_keymap_set_buffer_sloc0_1_0 + 1),a
	mov	a,_dynamic_keymap_set_buffer_sloc0_1_0
	orl	a,(_dynamic_keymap_set_buffer_sloc0_1_0 + 1)
	jz	_ak820_exit_044
; Reuse nearby return.
00102$:
;	quantum/dynamic_keymap.c:623: if (size > 28) return;
	mov	_dynamic_keymap_set_buffer_sloc1_1_0,_dynamic_keymap_set_buffer_sloc0_1_0
	mov	(_dynamic_keymap_set_buffer_sloc1_1_0 + 1),(_dynamic_keymap_set_buffer_sloc0_1_0 + 1)
; @replace 2007 11
	mov	a,#0x1c
	subb	a,_dynamic_keymap_set_buffer_sloc1_1_0
	clr	a
	subb	a,(_dynamic_keymap_set_buffer_sloc1_1_0 + 1)
	jc	_ak820_exit_044
;	free result
; Reuse nearby return.
00104$:
;	quantum/dynamic_keymap.c:625: dynamic_buffer_size_t count = size;
	mov	_dynamic_keymap_set_buffer_sloc2_1_0,_dynamic_keymap_set_buffer_sloc0_1_0
;	quantum/dynamic_keymap.c:629: if (offset >= dynamic_keymap_eeprom_size || dynamic_keymap_eeprom_size - offset < size)
; @replace 2032 8
	subb	a,(_dynamic_keymap_set_buffer_sloc0_1_0 + 1)
	jnc	00106$
00105$:
;	quantum/dynamic_keymap.c:630: return;
_ak820_exit_044 = .
	ret
00106$:
;	quantum/dynamic_keymap.c:634: if (!vial_unlocked) {
	jnb	_vial_unlocked,00231$
; @replace 2425 18
	movx	a,@dptr
	mov	r7,a
	cjne	r7,#0x10,00387$
00387$:
	jnc	_ak820_exit_045
;	quantum/dynamic_keymap.c:818: return;
; Reuse nearby return.
00104$:
;	quantum/dynamic_keymap.c:824: if (!ak820_macro_ready()) return;
	push	ar7
	lcall	_ak820_macro_ready
	pop	ar7
	jnc	_ak820_exit_045
; Reuse nearby return.
00106$:
;	quantum/dynamic_keymap.c:841: p = DYNAMIC_KEYMAP_MACRO_EEPROM_ADDR;
	mov	dptr,#_dynamic_keymap_macro_send_p_10001_583
	clr	a
; @replace 2463 8
	cjne	a,ar5,00108$
	mov	a,r4
	cjne	a,ar6,00108$
;	quantum/dynamic_keymap.c:852: return;
_ak820_exit_045 = .
	ret
00108$:
;	quantum/dynamic_keymap.c:854: if (eeprom_read_byte((const uint8_t *)(uintptr_t)p) == 0) {
	mov	ar1,r3
; @replace 2511 27
	mov	a,r4
	subb	a,r5
	mov	a,r7
	subb	a,r6
	jnc	_ak820_exit_040
; Reuse nearby stub.
00395$:
	jnb	_ak820_macro_cancelled,00396$
_ak820_exit_040 = .
	ljmp	00162$
00396$:
;	quantum/dynamic_keymap.c:877: uint8_t c = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
	lcall	_ak820_outline_0037
	lcall	_eeprom_read_byte
;	quantum/dynamic_keymap.c:878: if (!c || c >= 128) break;
	mov	a,dpl
	mov	r7,a
	jz	_ak820_exit_040
; Reuse nearby stub.
00397$:
	cjne	r7,#0x80,00398$
00398$:
	jnc	_ak820_exit_040
; Reuse nearby stub.
00399$:
;	quantum/dynamic_keymap.c:879: if (c != SS_QMK_PREFIX) {
	cjne	r7,#0x01,00400$
	sjmp	00123$
; @replace 2539 8
;	quantum/dynamic_keymap.c:880: send_char(c);
	mov	dpl, r7
	push	ar6
	push	ar5
	clr _ak820_tt_series
	lcall	_send_char
	pop	ar5
	pop	ar6
;	quantum/dynamic_keymap.c:881: for (uint8_t delay = DYNAMIC_KEYMAP_MACRO_DELAY; delay; --delay) wait_ms(1);
; @replace 2562 24
	mov	a,r2
	subb	a,#0x02
	mov	a,r3
	subb	a,#0x00
	jc	_ak820_exit_040
; Reuse nearby stub.
00401$:
;	quantum/dynamic_keymap.c:885: uint8_t op = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
	lcall	_ak820_outline_0037
	lcall	_eeprom_read_byte
;	quantum/dynamic_keymap.c:886: if (!op || op > VIAL_MACRO_EXT_UP) break;
	mov	a,dpl
	mov	r7,a
	jz	_ak820_exit_040
; Reuse nearby stub.
00402$:
	mov	a,r7
	add	a,#0xff - 0x07
	jc	_ak820_exit_040
; Reuse nearby stub.
00403$:
;	free result
;	quantum/dynamic_keymap.c:887: uint8_t low = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
	mov	dptr,#_dynamic_keymap_macro_send_p_10001_583
; @replace 2592 17
	lcall	_eeprom_read_byte
;	quantum/dynamic_keymap.c:888: if (!low) break;
	mov	a,dpl
	mov	r4,a
	jz	_ak820_exit_041
; Reuse nearby stub.
00404$:
;	quantum/dynamic_keymap.c:889: if (op <= SS_UP_CODE) {
	mov	a,r7
	add	a,#0xff - 0x03
	jc	00157$
;	free result
;	quantum/dynamic_keymap.c:891: ak820_macro_primitive = op != SS_TAP_CODE;
	clr _ak820_tt_series
	cjne	r7,#0x01,00406$
	setb	c
	sjmp	00407$
00406$:
; @replace 2646 8
	mov	a,r2
	cjne	a,ar5,00412$
	mov	a,r3
	cjne	a,ar6,00412$
_ak820_exit_041 = .
	ljmp	00162$
00412$:
;	quantum/dynamic_keymap.c:898: uint8_t high = eeprom_read_byte((const uint8_t *)(uintptr_t)p++);
	lcall	_ak820_outline_0199
; @replace 2665 10
	lcall	_eeprom_read_byte
;	quantum/dynamic_keymap.c:899: if (!high) break;
	mov	a,dpl
	mov	r3,a
	jz	_ak820_exit_041
; Reuse nearby stub.
00413$:
;	quantum/dynamic_keymap.c:900: if (op == SS_DELAY_CODE) {
	cjne	r7,#0x04,00149$
;	quantum/dynamic_keymap.c:901: uint16_t ms = (uint16_t)(low - 1) + (uint16_t)(high - 1) * 255u;
; @replace 2705 10
	dec	(_dynamic_keymap_macro_send_sloc1_1_0 + 1)
00416$:
	mov	a,r1
	orl	a,r2
	jz	_ak820_exit_039
; Reuse nearby stub.
00417$:
	mov	dptr,#0x0001
	lcall	_mDelaymS
;	quantum/dynamic_keymap.c:903: continue;
; @replace 2774 8
00158$:
;	quantum/dynamic_keymap.c:914: ak820_macro_primitive = false;
;	assignBit
	clr	_ak820_macro_primitive
_ak820_exit_039 = .
	ljmp	00160$
00162$:
;	quantum/dynamic_keymap.c:978: ak820_macro_primitive = false;
;	assignBit
; @replace 2842 4
	.globl _ak820_outline_0199
	.globl _ak820_outline_0202
	.globl _ak820_outline_0208
	.globl _ak820_outline_0209

	.globl _ak820_tt_series
