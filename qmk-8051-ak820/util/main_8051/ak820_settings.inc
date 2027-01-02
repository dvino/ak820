; @module ak820_settings.asm
; @before 8217eac0d259975e3b05cca9c88052390afe7c4a8347c874692433f7df0ac393
; @after 0426784349c385e8068e830155c44191ba851e37f7ad7489f79494baed885c57
; @replace 418 8
	lcall	_ak820_outline_0088
	orl	a,b
	jnz	00105$
00104$:
_ak820_exit_012 = .
	ljmp	_ak820_tailshare_00005
00105$:
;	keyboards/ajazz/ak820/ak820_settings.c:92: uint8_t pos = 6;
	mov	dptr,#_valid_fields_pos_10001_63
; @replace 455 11
	mov	a,r2
	subb	a,r4
	mov	a,r3
	subb	a,r5
	jc	_ak820_exit_012
;	free result
; Reuse nearby stub.
00114$:
;	keyboards/ajazz/ak820/ak820_settings.c:95: pos += 2;
	mov	dptr,#_valid_fields_pos_10001_63
	mov	a,#0x02
; @replace 731 8
	mov	a, dpl
	jnz	00130$
	.globl _ak820_tailshare_00006
_ak820_tailshare_00006 = .
_ak820_exit_010 = .
	ljmp	_ak820_xtail_00024
;	keyboards/ajazz/ak820/ak820_settings.c:142: for (i = 5; i < 50; ++i) if (current[i] != candidate[i]) break;
00130$:
	mov	r7,#0x05
; @replace 772 10
	lcall	_ak820_nvm_flush
;	keyboards/ajazz/ak820/ak820_settings.c:149: if (!ak820_nvm_ok()) return -1;
	lcall	_ak820_nvm_ok
	mov	a, dpl
	jz	_ak820_exit_010
; Reuse nearby direct.
00107$:
;	keyboards/ajazz/ak820/ak820_settings.c:150: publish();
	lcall	_publish
	sjmp	00115$
; @replace 909 8
	mov r6,#32
	mov dptr,#_raw_buffer
	jnz 00003$
00001$:
_ak820_exit_011 = .
	cjne r7,#27,00002$
00002$:
	jnc 00003$
	inc r7
; @replace 930 10
	inc dptr
	dec r6
	dec r6
	mov a,r6
	jnz	_ak820_exit_011
; Reuse nearby direct.
00005$:
	ret
00003$:
	mov a,#0xff
