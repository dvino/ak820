#!/usr/bin/env bash
# After replay.sh in the same private source copy. Arguments are the
# absolute paths of the generator and parent controls passed to replay.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
cd "$root"
qmk="$root/qmk-8051-ak820"
build="$qmk/.build/plus07"
out="$build/output/rust"
asm="$root/audits/ak820-asm-20270101"
ra="$root/audits/ak820-ralloc-20270101"
sim="$root/toolchains/sdcc-4.6.0/bin/s51"
[[ $# == 2 && ! -e "$build/fixture" ]]
python3 -B "$here/features.py" "$1" "$out" "$build/features"
python3 -B "$here/bitmap.py" "$1" "$out" "$build/bitmap"
python3 -B "$here/domains.py" > "$build/domains.json"
cmp "$here/domains.json" "$build/domains.json"
python3 -B "$here/linked_domains.py" "$1" "$2" "$out" "$build/linked-domains"
python3 -B "$here/recording.py" "$1" "$2" "$out" "$build/recording"
python3 -B tools/ak820-opt/compare.py "$1" "$out"
python3 -B "$ra/rgb_usb.py" "$1" "$out" "$build/mixed"
python3 -B "$ra/backlog.py" "$1" "$out" "$build/backlog"
python3 -B "$asm/ledger.py" "$1" "$out" "$build/ledger.json"
python3 -B "$asm/helpers.py" "$1" "$out" "$build/helpers" --jobs 7
python3 -B "$here/masks.py" "$1" "$2" "$out" "$build/masks"
python3 -B "$here/paths4.py" "$1" "$2" "$out" "$build/paths"
python3 -B "$here/journal.py" "$1" "$2" "$out" "$build/journal"
# The standard runtime proof pins the original IAP runner. Apply the
# changed count and fault target only to a separate copy of the test.
mkdir -p "$build/fixture/ak820_iap"
cp "$qmk/tests/ak820_iap/run.py" "$build/fixture/ak820_iap/"
ln -s "$qmk/tests/ak820_emitted" "$build/fixture/ak820_emitted"
patch -d "$build/fixture" -p1 --batch < "$root/audits/ak820-next-20270101/iap.patch"
python3 -B "$build/fixture/ak820_iap/run.py" --build-dir "$out" --s51 "$sim" \
    --output-dir "$build/iap" --iap-fault-profile guarded-erase
python3 -B "$qmk/tests/ak820_rgb/run.py" --output "$build/host-rgb.json"
python3 -B "$qmk/tests/ak820_usb/run.py" --os-indicators --mac-pc --gui-lock
bash "$here/host.sh" | tee "$build/host.log"
python3 -B "$here/delta.py" "$out/profile-tests/results.json" "$build/mixed/rgb-usb.json" "$build/backlog/backlog.json" "$build/delta.json"
