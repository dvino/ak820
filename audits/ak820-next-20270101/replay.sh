#!/usr/bin/env bash
# Run only in a fresh source copy. Arguments are the experimental compiler,
# 43451-byte generator control and 42980-byte parent, all absolute paths.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
old="$root/audits/ak820-asm-20270101"
work="$root/audits/next-analysis"
build="$root/qmk-8051-ak820/.build/next04"
out="$build/output/rust"
[[ $# == 3 && -x "$1/bin/sdcc" && ! -e "$build" && ! -e "$work" ]]
patches=("$old"/{foreground,light,copy}.patch "$here"/{firmware,models,outline}.patch)
mkdir "$work"
cp "$old"/{survey,tails,saves,roots,ledger,trim,reads}.py "$old/final-roots.json" "$work/"
cp "$here"/{asm,saves,copy-ledger}.json "$work/"
git apply --directory=audits/next-analysis "$here/analysis.patch"
for patch in "${patches[@]}"; do git apply --check "$patch"; git apply "$patch"; done
python3 -B tools/ak820-sdcc/allocator.py "$1" "$2" "$build"
python3 -B "$work/tails.py" "$build/rust" "$build/tails/rust"
python3 -B "$work/trim.py" "$2" "$3" "$build/rust" "$build/tails/rust" "$out"
printf '9fd8fb374ed5ba33bcc044d14e54ae9f036e1ada996bed57fce8ca0831103365  %s\n' "$out/ajazz_ak820_vial.ihx" | sha256sum -c -
python3 -B "$work/reads.py" "$2" "$build/tails/rust" "$out" "$build/reads"
python3 -B "$here/focus.py" "$2" "$3" "$out" "$build/focus"
