; @module quantum/caps_word.asm
; @before 5b155a2a6f380a9093a59bec46ef76fd3720e6e8c7ea151c72d726cae6cb292f
; @after 97c767bc722dfb19bb08de5975f85e6ae66286a7dc8481b4c9f7d2f7e4f099f1
; @replace 764 101
;	-----------------------------------------
;	 function caps_word_press_user
;	-----------------------------------------
_caps_word_press_user:
; Basic letters and minus are common. Only the seven layout-dependent
; keys consult the host lease. Never change the local language selector.
 mov a,dph
 jz 00102$
 cjne a,#2,00104$
 mov a,dpl
 cjne a,#0x2d,00104$
 sjmp 00115$
00102$:
 mov a,dpl
 add a,#-30
 add a,#26
 jc 00103$
 add a,#-36
 add a,#10
 jc 00115$
 mov a,dpl
 cjne a,#0x2d,00105$
 sjmp 00103$
00105$:
 cjne a,#0x2a,00106$
 sjmp 00115$
00106$:
 cjne a,#0x4c,00107$
 sjmp 00115$
00107$:
 add a,#-49
 add a,#2
 jc 00108$
 add a,#-9
 add a,#5
 jnc 00104$
00108$:
 lcall _ak820_os_indicator_get
 mov a,dpl
 jb acc.3,00103$
 jb acc.2,00104$
 jnb _caps_word_ru,00104$
00103$:
 mov dpl,#2
 lcall _add_weak_mods
00115$:
 mov dpl,#1
 ret
00104$:
 mov dpl,#0
 ret
	.area AK820LOW(CODE)
	.area CONST   (CODE)
	.area XINIT   (CODE)
__xinit__idle_timer:
	.byte #0x00, #0x00	; 0
	.area CABS    (ABS,CODE)

	.globl _ak820_os_indicator_get
