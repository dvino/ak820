; @module protocol/ch555/usb_ak820.asm
; @before 3b959915468d2a8e36366724a97fd44bc71bca7c54e9d7e6e9377224f642f1fb
; @after da0b9e73e15c11d738b51374b9d442aaa8b18547ac4fac1145d0437972fde037
; @replace 3611 51
;	tmk_core/protocol/ch555/usb_ak820.c:729: length = 1;
	mov	dptr,#_ak820_usb_raw_task_length_10000_479
	mov	a,#0x01
	movx	@dptr,a
; FD02 is a single volatile lease. Version 1 accepts modes 0..3 and
; no marker. Version 2 requires A8 at offset 5 and accepts modes 0..11.
; Both versions require GET value zero and reject all nonzero padding.
 mov dptr,#(_raw_buffer + 2)
 movx a,@dptr
 mov r5,a
 inc dptr
 movx a,@dptr
 mov r7,a
 inc dptr
 movx a,@dptr
 mov r6,a
 inc dptr
 movx a,@dptr
 cjne r5,#2,00841$
 cjne a,#0xa8,00843$
 mov a,r6
 add a,#-12
 sjmp 00845$
00841$:
 cjne r5,#1,00843$
 jnz 00124$
 mov a,r6
 add a,#-4
00845$:
 jc 00124$
 cjne r7,#1,00842$
 sjmp 00844$
00842$:
 mov a,r7
 orl a,r6
 jnz 00124$
00844$:
 mov r5,#26
00846$:
 inc dptr
 movx a,@dptr
 jnz 00124$
 djnz r5,00846$
 sjmp 00847$
00843$:
; Unknown or unmarked versions keep the old malformed v1 response.
 mov dptr,#(_raw_buffer + 2)
 mov a,#1
 movx @dptr,a
 sjmp 00124$
00847$:
;	tmk_core/protocol/ch555/usb_ak820.c:734: saved_ea = EA;
;	assignBit
	mov	c,_EA
	mov	_ak820_usb_raw_task_sloc1_1_0,c
; @replace 3694 46
;	assignBit
	mov	c,_ak820_usb_raw_task_sloc1_1_0
	mov	_EA,c
00124$:
; Leave the accepted version in place. Version 1 only sees LED bits.
 mov dpl,#10
 lcall _raw_clear_from
 mov dptr,#_ak820_usb_raw_task_length_10000_479
 movx a,@dptr
 mov dptr,#(_raw_buffer + 3)
 movx @dptr,a
 lcall _ak820_os_indicator_get
 mov r7,dpl
 mov dptr,#(_raw_buffer + 2)
 movx a,@dptr
 jnb acc.0,00848$
 anl ar7,#3
00848$:
 inc dptr
 inc dptr
 mov a,r7
 movx @dptr,a
 inc dptr
 mov a,#0xa8
 movx @dptr,a
 inc dptr
 mov a,#0xb8
 movx @dptr,a
 inc dptr
 mov a,#0x0b
 movx @dptr,a
 inc dptr
 clr a
 movx @dptr,a
 inc dptr
 mov a,#0x10
 movx @dptr,a
;	tmk_core/protocol/ch555/usb_ak820.c:755: goto raw_send;
	sjmp	00144$
00130$:
;	tmk_core/protocol/ch555/usb_ak820.c:758: raw_reply_without_nvm = raw_request_is_nonpersistent();
