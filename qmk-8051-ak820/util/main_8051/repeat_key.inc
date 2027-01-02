; @module quantum/repeat_key.asm
; @before 78c6cd8f1676b189eb4be8529e797c4050e0973e3cd32b58ee82ee29f418c131
; @after e6d679fffa7fb4b386faaead0c5886cd403913bef7a0ec065958e6948020f14b
; @replace 798 11
00102$:
;	quantum/repeat_key.c:99: if (processing_repeat_count) {
	mov	dptr,#_processing_repeat_count
	movx	a,@dptr
	jnz	_ak820_exit_050
;	quantum/repeat_key.c:100: return;
; Reuse nearby return.
00104$:
;	quantum/repeat_key.c:103: if (event->pressed) {
	mov	dptr,#_repeat_invoke_event_10000_186
	lcall	_ak820_outline_0007
; @replace 816 8
	lcall	_ak820_outline_0156
	orl	a,r4
	jnz	00108$
00105$:
_ak820_exit_050 = .
	ret
;	quantum/repeat_key.c:107: AK820_COPY_RECORD(registered_record, &last_record);
00108$:
	mov	dptr,#_ak820_copy_bytes_PARM_2
; @replace 852 10
	lcall	_ak820_outline_0181
;	quantum/repeat_key.c:112: if (!registered_record.keycode) return;
	mov	a,r3
	orl	a,r4
	jz	_ak820_exit_050
; Reuse nearby return.
00112$:
;	quantum/repeat_key.c:114: registered_mods = 0;
	mov	dptr,#_registered_mods
	clr	a
