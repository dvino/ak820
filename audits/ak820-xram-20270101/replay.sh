#!/usr/bin/env bash
# Run only in a fresh source copy. Use the complete generator and Vial
# output trees from the preceding experiments, with their original siblings.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
old="$root/audits/ak820-asm-20270101"
previous="$root/audits/ak820-next-20270101"
vial="$root/audits/ak820-vialplus-20270101"
work="$root/audits/ram-analysis"
models="$root/audits/xram-models"
build="$root/qmk-8051-ak820/.build/ram09"
frozen="$build/output/rust"
trial="$build/placed/rust"
[[ $# == 2 && ! -e "$build" && ! -e "$work" && ! -e "$models" ]]
[[ "$1" == /* && "$2" == /* && -f "$2/../../final/parameter-spills-context.json" ]]
mkdir "$work" "$models"
cp "$old"/{survey,tails,saves,roots,ledger,trim,reads}.py "$old/final-roots.json" "$work/"
git apply --directory=audits/ram-analysis "$vial/analysis.patch"
cp "$vial"/*.py "$vial/domains.json" "$models/"
patch --batch -d "$models" -p1 < "$here/models.patch"
for patch in "$old"/{foreground,light,copy}.patch "$previous"/{firmware,models}.patch \
             "$vial"/{firmware,models}.patch "$here/outline.patch"; do
    git apply --check "$patch"
    git apply "$patch"
done
python3 -B "$here/link.py" "$1" "$2" "$frozen"
python3 -B "$here/place.py" "$1" "$frozen" "$trial"
python3 -B "$here/audit.py" "$1" "$2" "$frozen" "$trial" "$build/audit.json"
printf '6ccd3216a867916e93c1297ae03506d1e722c13ddeefcdeb009a33964dd310a9  %s\n' "$trial/ajazz_ak820_vial.ihx" | sha256sum -c -
