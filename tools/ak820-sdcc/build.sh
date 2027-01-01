#!/usr/bin/env bash
# Rebuild only SDCC itself. Keep both compilers outside the pinned toolchain.
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "Usage: bash build.sh sdcc-src-4.6.0.tar.bz2 NEW_DIRECTORY" >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$here/../.." && pwd -P)
archive=$(realpath "$1")
work=$(realpath -m "$2")
if [[ "$work" == "$root" || "$work" == "$root/"* || "$work" =~ [[:space:]] ]]; then
    echo "Choose a new directory outside the checkout, without spaces" >&2
    exit 2
fi
sha=5fd6a93e5997ce01756868fe35e441095cfb637894a80c262514a634094973b6
printf '%s  %s\n' "$sha" "$archive" | sha256sum --check -
mkdir "$work"
tar -xjf "$archive" -C "$work"
cd "$work/sdcc-4.6.0"
export CFLAGS='-O2 -g0' CXXFLAGS='-O1 -g0'
mapfile -t ports < <(./configure --help | awk '/^  --disable-.*-port / && !/mcs51/{print $1}')
./configure "${ports[@]}" --disable-ucsim --disable-device-lib --disable-packihx \
    --disable-sdcpp --disable-sdcdb --disable-sdbinutils --disable-non-free --prefix="$work/local"
mkdir -p bin
make -C src -j3
cp -a --reflink=auto "$root/toolchains/sdcc-4.6.0" "$work/stock"
install -m 755 src/sdcc "$work/stock/bin/sdcc"
patch --batch --fuzz=0 -p1 < "$here/sdcc-4.6.0.patch"
# The version string lives outside the patched backend.
touch src/SDCCmain.c
make -C src -j3 SDCC_SUB_VERSION=ak820-exp
cp -a --reflink=auto "$work/stock" "$work/patched"
install -m 755 src/sdcc "$work/patched/bin/sdcc"
for compiler in "$work"/{stock,patched}/bin/sdcc; do
    "$compiler" --version
    sha256sum "$compiler"
done
