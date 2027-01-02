; @module ak820_nvm.asm
; @before edf4cd89f0b206b4d70a22125fc22d1813b710e8e66d6e4f79e6fc1ed701dcb4
; @after c04f7c27f874de665455a6eb8e33a356448f0562ffeed8a58ab1a913b4e125d5
; @replace 64 9
;--------------------------------------------------------
; bit data
;--------------------------------------------------------
	.area BSEG    (BIT)
_page_valid::
	.ds 1
_page_dirty:
	.ds 1
_storage_failed:
; @replace 82 11
;--------------------------------------------------------
; uninitialized external ram data
;--------------------------------------------------------
	.area XSEG    (XDATA)
_page_data::
	.ds 64
_cached_page::
	.ds 1
_batch_depth:
	.ds 1
_first_failure_stage:
