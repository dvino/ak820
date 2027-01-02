; @module ak820_os_indicators.asm
; @before 6d13d2b40ca5efe6dd2c6d39ff0b3969a105a5c83827a04db4d0d087b4aee7dc
; @after 74efbc59a0f153a9492ae3527416558e8846a16fe15e054dc8d6c9ea95603ef3
; @replace 687 23
;	-----------------------------------------
;	 function ak820_os_indicator_value
;	-----------------------------------------
_ak820_os_indicator_value:
; Preserve Mac/PC brightness across the lease lookup. The indicator
; uses only the low bits, even when the host only requests Caps Word.
 push dpl
 lcall _ak820_os_indicator_get
 mov a,dpl
 pop dpl
 anl a,#3
 jz 00106$
 dec a
 jz 00101$
 dec a
 jz 00102$
 sjmp 00103$
00101$:
	ljmp	_ak820_xtail_00000
00102$:
	.globl _ak820_xtail_00024
; @replace 714 29
00103$:
;	keyboards/ajazz/ak820/ak820_os_indicators.c:30: phase = (uint8_t)(timer_read() >> 4);
	lcall	_timer_read
	lcall	_ak820_outline_0068
 mov a,r6
 jnb acc.7,00105$
 cpl a
00105$:
 add a,acc
 mov dpl,a
00106$:
 ret
	.area CSEG    (CODE)
	.area CONST   (CODE)
	.area XINIT   (CODE)
	.area CABS    (ABS,CODE)
