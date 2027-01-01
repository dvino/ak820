#!/usr/bin/env bash
# SDCC's harness records individual errors in its summary even if make exits 0.
set -euo pipefail
if [[ $# == 1 ]]; then
    pair=(stock patched)
elif [[ $# == 2 && $2 == --allocator ]]; then
    pair=(patched allocator)
else
    echo "Usage: bash regress.sh DIRECTORY_CREATED_BY_BUILD_SH [--allocator]" >&2
    exit 2
fi
work=$(realpath "$1")
cd "$work/sdcc-4.6.0/support/regression"
for name in "${pair[@]}"; do
    tools="$work/$name"
    out="results-$name"
    tmp="gen-$name"
    if [[ -e "$out" || -e "$tmp" ]]; then
        echo "Test output already exists for $name" >&2
        exit 1
    fi
    PATH="$tools/bin:$PATH" make -j8 test-mcs51-large TMP_DIR="$tmp" RESULTS_DIR="$out" \
        SDCC="$tools/bin/sdcc --opt-code-size" EMU="$tools/bin/s51" \
        LIBDIR="$tools/share/sdcc/lib/large" INC_DIR="$tools/share/sdcc/include"
    grep -F "Summary for 'mcs51-large': 0 failures, 30222 tests, 6369 test cases," \
        "$out/mcs51-large.sum"
done
