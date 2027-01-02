; @module ak820_leader.asm
; @before 1d6067ba1a309a4eff8253bd21c0528eb289d1fa62241437cc3ee9d7d9334b32
; @after 8a9d477a759a62832dd872df3067fc722044bab2fee44a1bfe18644a9dbb3c31
; @replace 942 8
;	keyboards/ajazz/ak820/ak820_leader.c:90: return false;
	clr	c
;	keyboards/ajazz/ak820/ak820_leader.c:91: }
	ret
; A generated prefix has no physical key to suppress. Start at the
; emitted edge, not the timestamp of a delayed gesture's first member.
; function ak820_generated_leader
_ak820_generated_leader::
	mov a,r3
	jz 00522$
	jb _leader_running,00522$
	mov dptr,#_leader_pending
	movx a,@dptr
	inc a
	jnz 00522$
	setb _leader_waiting
	lcall _timer_read
	mov a,dpl
	mov r5,dph
	mov dptr,#_leader_started
	movx @dptr,a
	inc dptr
	mov a,r5
	movx @dptr,a
00522$:
	ret
	.globl _timer_read
	.area CSEG    (CODE)
	.area CONST   (CODE)
	.area CONST   (CODE)
	.globl _ak820_leader_process_masks_10001_660
