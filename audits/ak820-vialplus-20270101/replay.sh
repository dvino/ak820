#!/usr/bin/env bash
# Run only in a fresh source copy. Arguments are the experimental compiler,
# 43451-byte generator control and 42705-byte parent, all absolute paths.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
old="$root/audits/ak820-asm-20270101"
work="$root/audits/plus-analysis"
build="$root/qmk-8051-ak820/.build/plus07"
out="$build/output/rust"
[[ $# == 3 && -x "$1/bin/sdcc" && ! -e "$build" && ! -e "$work" ]]
parent="$root/audits/ak820-next-20270101"
patches=("$old"/{foreground,light,copy}.patch "$parent"/{firmware,models}.patch "$here"/{firmware,models,outline}.patch)
mkdir "$work"
cp "$old"/{survey,tails,saves,roots,ledger,trim,reads}.py "$old/final-roots.json" "$work/"
cp "$here"/{asm,saves,copy-ledger}.json "$work/"
git apply --directory=audits/plus-analysis "$here/analysis.patch"
for patch in "${patches[@]}"; do git apply --check "$patch"; git apply "$patch"; done
python3 -B tools/ak820-sdcc/allocator.py "$1" "$2" "$build"
python3 -B "$work/tails.py" "$build/rust" "$build/tails/rust"
python3 -B "$work/trim.py" "$2" "$3" "$build/rust" "$build/tails/rust" "$out"
printf 'b783d63e1aa90b15598f4071be77895f7a3610fea2ce7768e575735118ed5c1d  %s\n' "$out/ajazz_ak820_vial.ihx" | sha256sum -c -
python3 -B "$work/reads.py" "$2" "$build/tails/rust" "$out" "$build/reads"
python3 -B "$here/focus.py" "$2" "$3" "$out" "$build/focus"
