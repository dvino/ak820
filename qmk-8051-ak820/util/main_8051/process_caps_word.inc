; @module quantum/process_keycode/process_caps_word.asm
; @before 67238dc39647ae144ce55cfc330f90c5e64d28cea193518a85110970911c49bb
; @after 39b9646eebecaf7113eca40483c855b660a802ba04768b331e269fe3fa6a03ea
; @replace 683 32
;	quantum/process_keycode/process_caps_word.c:40: void ak820_caps_word_select(uint16_t keycode) {
;	-----------------------------------------
;	 function ak820_caps_word_select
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
_ak820_caps_word_select:
	lcall	_ak820_outline_0134
	clr a
	cjne r7,#0x7e,00104$
	cjne r6,#2,00103$
	mov c,_caps_word_ru
	cpl c
	rlc a
	sjmp 00104$
00103$:
	cjne r6,#1,00104$
	inc a
00104$:
	mov dpl,a
	ljmp	_ak820_caps_word_configure
;------------------------------------------------------------
;Allocation info for local variables in function 'caps_word_shift_cancel'
;------------------------------------------------------------
; @replace 1043 11
	pop	ar6
	pop	ar7
;	quantum/process_keycode/process_caps_word.c:269: if (!record->event.pressed) {
	lcall	_ak820_outline_0002
	jz	_ak820_exit_046
;	quantum/process_keycode/process_caps_word.c:270: return true;
; Reuse nearby stub.
00143$:
;	quantum/process_keycode/process_caps_word.c:273: if (!(mods & ~(MOD_MASK_SHIFT | MOD_BIT(KC_RALT)))) {
	mov	a,r3
	anl	a,#0x9d
; @replace 1133 8
	jz	00158$
;	quantum/process_keycode/process_caps_word.c:363: send_keyboard_report();
	lcall	_send_keyboard_report
;	quantum/process_keycode/process_caps_word.c:364: return true;
_ak820_exit_046 = .
	ljmp	_ak820_tailshare_00022
00158$:
;	quantum/process_keycode/process_caps_word.c:368: caps_word_off();
	lcall	_caps_word_off
