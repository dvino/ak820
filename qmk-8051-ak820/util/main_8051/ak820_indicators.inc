; @module ak820_indicators.asm
; @before ad5edfc6735da36e55d67404961af51de8e7a4558fee462a99d7f2efa05d8076
; @after 0bd3f98d2850abeac6f03b2677dc19121af22acec69ebfcb09ad15292573e567
; @replace 770 15
	mov	c,_IE_PWM_I2C
	mov	_ak820_update_indicators_irq_enabled_10000_283,c
;	keyboards/ajazz/ak820/ak820_indicators.c:102: if (D0UsbConfig && !(USB_SleepStatus & 2)) {
	mov	a,_D0UsbConfig
	jz	00110$
;
;
	mov	a,_USB_SleepStatus
	jb	acc.1,00110$
;
;
;	keyboards/ajazz/ak820/ak820_indicators.c:104: caps = (uint8_t)(0u - (((KB_USB_SetReport >> 1) & 1u) | (uint8_t)is_caps_word_on()));
	mov	dptr,#_KB_USB_SetReport
	movx	a,@dptr
	rr	a
; @replace 798 14
	clr	a
	subb	a,r4
	mov	r7,a
;	keyboards/ajazz/ak820/ak820_indicators.c:105: if ((layer_state | default_layer_state) & (layer_state_t)~1) {
	lcall	_ak820_active_layers
;
;
;
;
;
	anl	a,#0xfe
	jz	00105$
;	keyboards/ajazz/ak820/ak820_indicators.c:106: layer = 0xff;
	mov	r6,#0xff
; @replace 877 20
	mov	dptr,#(_ak820_led_dma + 0x011c)
	mov	a,r7
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_indicators.c:135: ak820_led_dma[0x11d] = caps;
	inc	dpl
;
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_indicators.c:137: ak820_led_dma[0x13c] = (layer | os) ? 0xff : 0;
	mov	a,r5
	orl	a,r6
	jz	00115$
	mov	a,#0xff
00115$:
;
	mov	dptr,#(_ak820_led_dma + 0x013c)
;
	movx	@dptr,a
;	keyboards/ajazz/ak820/ak820_indicators.c:138: ak820_led_dma[0x13f] = os;
	mov	dptr,#(_ak820_led_dma + 0x013f)
	mov	a,r5
; @replace 918 4
	.globl _ak820_outline_0076
	.globl _ak820_outline_0080
	.globl _ak820_outline_0134
	.globl _ak820_outline_0166

; Effective layer mask. DPTR points to the second of two consecutive
; one-byte XISEG objects on return. Only A, DPTR and R4 are written.
	.area CSEG (CODE)
; function ak820_active_layers
_ak820_active_layers::
	mov	dptr,#_default_layer_state
	movx	a,@dptr
	mov	r4,a
	inc	dptr
	movx	a,@dptr
	orl	a,r4
	ret
