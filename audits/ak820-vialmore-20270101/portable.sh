#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../qmk-8051-ak820"
python3 -B tests/ak820_combo/run.py
python3 -B tests/ak820_key_overrides/host.py
python3 -B tests/ak820_tap_dance/host.py --sdcc ../toolchains/sdcc-4.6.0/bin/sdcc
python3 -B tests/ak820_dynamic_macro/host.py
