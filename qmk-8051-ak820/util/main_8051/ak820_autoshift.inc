; @module ak820_autoshift.asm
; @before 909c7b599f49da5c3bf025afd898879d4fac2493d51acc5a2509edd9f0e5bfbd
; @after fcf6e41f6ec87d09619b3070192fd26d95257e3ed98c11c4f945e86286e45884
; @replace 777 8
;	keyboards/ajazz/ak820/ak820_autoshift.c:46: as_state = 0;
	mov	dptr,#_as_state
	clr	a
	movx	@dptr,a
; A=0 just cleared as_state. Drop the generated press without blocking the
; physical member at the same matrix position. Keep the saved code in R7.
	jnb	_ak820_combo_shift_owner,00902$
	clr	_ak820_combo_shift_owner
	mov	dptr,#(_ak820_combo_saved + 5)
	movx	@dptr,a
	sjmp	00102$
00902$:
;	keyboards/ajazz/ak820/ak820_autoshift.c:51: uint8_t id = as_saved.event.key.row * MATRIX_COLS + as_saved.event.key.col;
	mov	dptr,#(_as_saved + 0x0001)
	movx	a,@dptr
	lcall	_ak820_outline_0212
; @replace 1354 4
	.globl _ak820_outline_0191
	.globl _ak820_outline_0199
	.globl _ak820_outline_0206
	.globl _ak820_outline_0212
	.globl _ak820_combo_saved
	.globl _ak820_combo_shift_owner
