#!/usr/bin/env bash
# Fresh disposable source copy only. Generator and Vial main controls must
# keep their original binaries, assembly trees and spill analysis.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
old="$root/audits/ak820-asm-20270101"
previous="$root/audits/ak820-next-20270101"
vial="$root/audits/ak820-vialplus-20270101"
ram="$root/audits/ak820-xram-20270101"
work="$root/audits/ram-analysis"
models="$root/audits/more-tests"
proof="$root/audits/more-ram"
build="$root/qmk-8051-ak820/.build/more01"
source="$build/source/rust"
frozen="$build/frozen/rust"
trial="$build/placed/rust"
[[ $# == 2 && ! -e "$build" && ! -e "$work" && ! -e "$models" && ! -e "$proof" ]]
[[ "$1" == /* && "$2" == /* && -f "$2/../../final/parameter-spills-context.json" ]]
mkdir "$work" "$models" "$proof"
cp "$old"/{survey,tails,saves,roots,ledger,trim,reads}.py "$old/final-roots.json" "$work/"
git apply --directory=audits/ram-analysis "$vial/analysis.patch"
cp "$vial"/*.py "$models/"
cp "$vial/domains.json" "$models/prior.json"
cp "$here"/{extra,physical}.py "$here/domains.json" "$models/"
cp "$ram"/{layout,flow,pack,link,place,audit,stress}.py "$proof/"
patch --batch --fuzz=0 -d "$proof" -p1 < "$here/proof.patch"
patch --batch --fuzz=0 -d "$models" -p1 < "$ram/models.patch"
patch --batch --fuzz=0 -d "$models" -p1 < "$here/models.patch"
for patch in "$old"/{foreground,light,copy}.patch "$previous"/{firmware,models}.patch \
             "$vial"/{firmware,models}.patch "$here"/{firmware,fixtures,outline}.patch; do
    git apply --check "$patch"
    git apply "$patch"
done
python3 -B "$here/actions.py" "$1" "$2" "$source"
python3 -B "$proof/link.py" "$1" "$source" "$frozen"
python3 -B "$proof/place.py" "$1" "$frozen" "$trial"
python3 -B "$proof/audit.py" "$1" "$source" "$frozen" "$trial" "$build/audit.json"
printf '6c6a173aeb64a9dd7126a7e81b1100a8578ece11a637bc7eabe01e51a34636a0  %s\n' "$trial/ajazz_ak820_vial.ihx" | sha256sum -c -
