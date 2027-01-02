; @module quantum/process_keycode/process_rgb.asm
; @before a8a2c16771b723d6fbfb2e82acadf55b2f94d7c240ef3d6cf928c9a7dd315e20
; @after e9c0b71972be91962a500a321d9448f65947428abc020ad28037abce610b8608
; @replace 600 86
;	 function process_rgb
;	-----------------------------------------
_process_rgb:
	lcall	_ak820_outline_0134
; RGB commands use the release edge. Backlight commands use the press
; edge and the same RGB state, deferred save and frame machinery.
	cjne r7,#0x78,00402$
	mov ar5,r6
	mov dptr,#_process_rgb_PARM_2
	lcall _ak820_outline_0066
	lcall _ak820_outline_0002
	jnz 00405$
	mov a,r5
	add a,#-0x20
	jz 00401$
	mov r6,a
	add a,#-11
	jc 00403$
	dec r6
	lcall _get_mods
	mov a,dpl
	anl a,#0x22
	jz 00404$
	mov a,#1
	xrl a,r6
	mov r6,a
00404$:
	mov dpl,r6
	sjmp 00411$
00401$:
	lcall _rgb_matrix_toggle
	sjmp 00413$
00402$:
	mov dpl,#1
	ret
00403$:
; A = key - 0x782b. Existing disabled modes 782e..7834 consume release.
	cjne a,#10,00420$
00420$:
	jnc 00402$
	cjne a,#3,00421$
00421$:
	jnc 00413$
	mov dptr,#_process_rgb_modes_50000_293
	movc a,@a+dptr
	sjmp 00412$
00405$:
	cjne r5,#3,00422$
00422$:
	jnc 00407$
	cjne r5,#2,00406$
	sjmp 00401$
00406$:
; ON = 0 and OFF = 1. Toggle only when the current state differs.
	lcall _rgb_matrix_is_enabled
	mov a,dpl
	xrl a,r5
	jz 00401$
	sjmp 00413$
00407$:
	cjne r5,#5,00408$
	mov dpl,#0
	sjmp 00411$
00408$:
	jc 00409$
	cjne r5,#6,00402$
	lcall _rgb_matrix_get_mode
	mov a,#2
	cjne a,dpl,00412$
	dec a
	sjmp 00412$
00409$:
; DOWN = 3 and UP = 4 map to adjust(7) and adjust(6).
	mov a,#10
	clr c
	subb a,r5
	mov dpl,a
00411$:
	lcall _ak820_rgb_adjust
	sjmp 00413$
00412$:
	mov dpl,a
	lcall _rgb_matrix_mode
00413$:
	mov dpl,#0
	ret
	.area CSEG    (CODE)
	.area CONST   (CODE)
	.area CONST   (CODE)
; @replace 694 4
; Experimental exact instruction outlining.
	.globl _ak820_outline_0002
	.globl _ak820_outline_0066
	.globl _ak820_outline_0134
	.globl _rgb_matrix_is_enabled
