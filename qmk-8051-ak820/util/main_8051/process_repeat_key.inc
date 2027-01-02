; @module quantum/process_keycode/process_repeat_key.asm
; @before e57594d7cdc94521753a0b25ea6351b5d1e4438e760855c75984463292a8c07b
; @after 9477bcf622176d60c086559fee7b422f8e25860da658841e4ed555b14975484e
; @replace 617 8
_remember_last_key_user:
;	quantum/process_keycode/process_repeat_key.c:23: return true;
	.globl _ak820_tailshare_00024
_ak820_tailshare_00024 = .
_ak820_exit_047 = .
	ljmp	_ak820_xtail_00001
;------------------------------------------------------------
;Allocation info for local variables in function 'remember_last_key'
;------------------------------------------------------------
; @replace 636 11
	lcall	_ak820_outline_0127
;	quantum/process_keycode/process_repeat_key.c:91: if (get_repeat_key_count()) {
	lcall	_get_repeat_key_count
	mov	a, dpl
	jnz	_ak820_exit_047
;	quantum/process_keycode/process_repeat_key.c:92: return true;
; Reuse nearby direct.
00102$:
;	quantum/process_keycode/process_repeat_key.c:95: if (record->event.pressed) {
	mov	dptr,#_process_last_key_PARM_2
	lcall	_ak820_outline_0007
