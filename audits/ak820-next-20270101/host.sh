#!/usr/bin/env bash
# Host-only journal, diagnostics and macro fault-injection checks.
set -euo pipefail
cd "$(dirname "$0")/../../qmk-8051-ak820"
board=keyboards/ajazz/ak820
out=$(mktemp -d)
trap 'rm -f "$out/nvm"; rmdir "$out"' EXIT
export ASAN_OPTIONS=detect_leaks=0
for test in tests/ak820_diagnostic/nvm_harness.c "$board/tests/nvm_powercut.c"; do
    cc -std=c11 -O1 -g -Wall -Wextra -Werror -Wno-clobbered -Wno-int-to-pointer-cast \
       -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer \
       -I"$board" "$test" "$board/ak820_nvm.c" "$board/ak820_crc.c" -o "$out/nvm"
    "$out/nvm"
done
python3 -B tests/ak820_macro_guard/powercut.py
