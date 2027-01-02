; @module protocol/host.asm
; @before d7ed454d32334694b9f2deacc830984865961e5a0231d972452d298cbe924491
; @after 4775d5b61a659c3ed70519ef599d58c4e46dd8f279730ae2a0da7ab96671a237
; @replace 635 10
	lcall	_ak820_outline_0127
;	tmk_core/protocol/host.c:103: if (!driver) return;
	mov	dptr,#_driver
	lcall	_ak820_outline_0053
	jz	_ak820_exit_028
; Reuse nearby return.
00102$:
;	tmk_core/protocol/host.c:105: if (keyboard_protocol && keymap_config.nkro) {
	mov	dptr,#_keyboard_protocol
	movx	a,@dptr
; @replace 678 8
	inc	r7
	sjmp	00110$
00112$:
;	tmk_core/protocol/host.c:131: }
_ak820_exit_028 = .
	ret
;------------------------------------------------------------
;Allocation info for local variables in function 'host_mouse_send'
;------------------------------------------------------------
; @replace 695 10
	movx	@dptr,a
;	tmk_core/protocol/host.c:158: if (!driver) return;
	mov	dptr,#_driver
	lcall	_ak820_outline_0053
	jz	_ak820_exit_028
; Reuse nearby return.
00102$:
;	tmk_core/protocol/host.c:159: report_extra_t report = {
	mov	dptr,#_host_extra_send_report_id_10000_202
	movx	a,@dptr
