; @module quantum/via.asm
; @before 99b3496e54a7c33ab8980b004fd75f6cfa3797951775e6e8b20e377adaa6ff52
; @after dbb5e74b2a95429310e01cb86c4f20861e4e26a2894b6b7a7859bf925f273f7f
; @replace 1032 12
	cjne	r7,#0x0e,00580$
	inc	a
00580$:
	mov	r6,a
	jnz	_ak820_exit_051
; Reuse nearby stub.
00582$:
	cjne	r7,#0x0f,00583$
_ak820_exit_051 = .
	ljmp	00146$
00583$:
	cjne	r7,#0x10,00584$
	ljmp	00162$
; @replace 1120 14
	inc dptr
	mov	a,r2
	movx	@dptr,a
;	quantum/via.c:308: break;
_ak820_exit_052 = .
	ljmp	00180$
;	quantum/via.c:310: case id_switch_matrix_state: {
00122$:
;	quantum/via.c:313: if (!vial_unlocked)
	jnb	_vial_unlocked,_ak820_exit_052
; Reuse nearby stub.
00596$:
;	quantum/via.c:320: ak820_copy_bytes(command_data + 1, matrix, sizeof(matrix));
	mov	dptr,#_ak820_copy_bytes_PARM_2
	mov	a,#_matrix
; @replace 1310 11
	inc	a
00603$:
	mov	r5,a
	jz	00148$
	jnb	_vial_unlocked,_ak820_exit_055
;	quantum/via.c:481: return;
; Reuse nearby return.
00148$:
;	quantum/via.c:487: uint16_t offset = (command_data[0] << 8) | command_data[1];
	mov	dptr,#(_raw_buffer + 0x0001)
	lcall	_ak820_outline_0211
; @replace 1334 11
	jnc	00153$
;	free result
;	quantum/via.c:491: if (*command_id == id_dynamic_keymap_macro_set_buffer) return;
	mov	a,r5
	jz	_ak820_exit_054
; Reuse nearby stub.
00608$:
_ak820_exit_055 = .
	ret
;	quantum/via.c:493: break;
00153$:
;	quantum/via.c:495: switch (*command_id) {
; @replace 1357 8
	mov	dptr,#_dynamic_keymap_macro_get_buffer_PARM_3
	lcall	_ak820_outline_0012
	lcall	_dynamic_keymap_macro_get_buffer
;	quantum/via.c:498: break;
_ak820_exit_054 = .
	ljmp	00180$
;	quantum/via.c:499: case id_dynamic_keymap_macro_set_buffer:
00155$:
;	quantum/via.c:501: if (size > length - 4 || !dynamic_keymap_macro_set_buffer(offset, size, &command_data[3])) return;
; @replace 1368 11
	mov	dptr,#_dynamic_keymap_macro_set_buffer_PARM_3
	lcall	_ak820_outline_0012
	lcall	_dynamic_keymap_macro_set_buffer
	mov	a, dpl
	jnz	_ak820_exit_053
; Reuse nearby stub.
00612$:
_ak820_exit_056 = .
	ret
;	quantum/via.c:506: case id_dynamic_keymap_get_buffer:
00159$:
;	quantum/via.c:507: dynamic_keymap_get_buffer(offset, size, &command_data[3]);
; @replace 1382 8
	mov	dptr,#_dynamic_keymap_get_buffer_PARM_3
	lcall	_ak820_outline_0012
	lcall	_dynamic_keymap_get_buffer
;	quantum/via.c:508: break;
_ak820_exit_053 = .
	ljmp	00180$
;	quantum/via.c:509: default: /* id_dynamic_keymap_set_buffer */
00160$:
;	quantum/via.c:510: dynamic_keymap_set_buffer(offset, size, &command_data[3]);
; @replace 1397 10
;	quantum/via.c:515: case id_dynamic_keymap_macro_reset: {
	sjmp	00180$
00162$:
;	quantum/via.c:517: if (!vial_unlocked) return;
	jnb	_vial_unlocked,_ak820_exit_056
; Reuse nearby return.
00164$:
;	quantum/via.c:519: dynamic_keymap_macro_reset();
	lcall	_dynamic_keymap_macro_reset
;	quantum/via.c:520: break;
