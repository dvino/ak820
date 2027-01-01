#!/usr/bin/env bash
# Add a third compiler to an isolated build.sh tree. Leave the first two intact.
set -euo pipefail
if [[ $# != 1 ]]; then
    echo "Usage: bash allocator.sh DIRECTORY_CREATED_BY_BUILD_SH" >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd -P)
work=$(realpath "$1")
cd "$work/sdcc-4.6.0"
test -f "$work/patched/bin/sdcc" && test -f src/sdcc
cmp "$work/patched/bin/sdcc" src/sdcc
if [[ -e "$work/allocator" || -L "$work/allocator" ]]; then
    echo "Allocator output already exists" >&2
    exit 1
fi
sha256sum --check - <<'HASHES'
e214687a4451b2bad325fea2f2794a4a85189a4a2c6328a5ef9d3f20cbccd302  src/mcs51/gen.c
ba4b90a718ef6f14a4b341de020655026ad07426f99d42cbe365a96a4c5db6d6  src/mcs51/ralloc.c
21bd6449bc34c587180a98aa044f2ba60faadb7ec12ec8343f6c6d56fa122ea9  src/mcs51/peeph.def
HASHES
patch --batch --forward --fuzz=0 -p1 < "$here/ralloc-4.6.0.patch"
export CFLAGS='-O2 -g0' CXXFLAGS='-O1 -g0'
touch src/SDCCmain.c
make -C src -j3 SDCC_SUB_VERSION=ak820-ra
cp -a --reflink=auto "$work/patched" "$work/allocator"
install -m 755 src/sdcc "$work/allocator/bin/sdcc"
"$work/allocator/bin/sdcc" --version
sha256sum "$work/allocator/bin/sdcc"
