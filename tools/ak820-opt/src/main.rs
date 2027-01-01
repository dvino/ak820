//! Offline MCS-51 peephole optimizer. Input is a stream of relocated instruction
//! boundaries ("PC HEXBYTES", blank line between single-entry windows). Emit proposed
//! "PC OLD NEW" edits. The driver checks them independently and reassembles.
#![forbid(unsafe_code)]

mod pages;

use std::io::{self, Read};

const XRAM: std::ops::Range<u16> = 0x0440..0x1000;

#[derive(Debug, PartialEq)]
struct Edit<'a> {
    pc: u16,
    old: &'a str,
    new: &'static str,
}

// Preserve instruction identity for the relocation checker, even for an
// idempotent load. All alternatives take at most MOV DPTR's two C52 cycles.
fn cheaper_load(current: u16, target: u16) -> Option<&'static str> {
    let [hi, lo] = current.to_be_bytes();
    let [th, tl] = target.to_be_bytes();
    match (th, tl) {
        _ if target == current => Some("00"), // NOP
        _ if current.checked_add(1) == Some(target) => Some("a3"), // INC DPTR
        _ if th == hi && lo.checked_sub(1) == Some(tl) => Some("1582"), // DEC DPL
        _ if tl == lo && hi.checked_add(1) == Some(th) => Some("0583"), // INC DPH
        _ if tl == lo && hi.checked_sub(1) == Some(th) => Some("1583"), // DEC DPH
        _ => None,
    }
}

// Positive list. Unknown instructions, unconditional transfers, calls and possible
// DPL/DPH, DPS or control-register writes kill the fact. No symbol spelling
// is trusted to prove that a direct operand is ordinary internal RAM.
fn preserves_dptr(bytes: &[u8]) -> bool {
    matches!(bytes,
        [0x00 | 0x04 | 0x14 | 0xe4 | 0xf4 | 0xe0 | 0xf0 | 0xe8..=0xef | 0xf8..=0xff
         | 0x13 | 0x23 | 0x33 | 0x03 | 0xc4 | 0xc3 | 0xd3 | 0x38..=0x3f | 0x98..=0x9f
         | 0x28..=0x2f | 0x48..=0x4f | 0x58..=0x5f | 0x68..=0x6f] |
        // These branches cannot write DPTR. The driver starts a new
        // window at every branch target, even one inside this window.
        [0x40 | 0x50 | 0x60 | 0x70 | 0xd8..=0xdf, _] |
        [0x20 | 0x30 | 0xb4..=0xbf, _, _] |
        [0x74 | 0x78..=0x7f | 0x24 | 0x34 | 0x94 | 0x44 | 0x54 | 0x64, _] |
        [0xe5 | 0xf5 | 0x42 | 0x52 | 0x62 | 0x88..=0x8f, 0x00..=0x7f] |
        [0x85, 0x00..=0x7f, 0x00..=0x7f] |
        [0x43 | 0x53 | 0x63, 0x00..=0x7f, _])
}

fn optimize(input: &str) -> Result<Vec<Edit<'_>>, String> {
    let mut edits = Vec::new();
    let mut dptr: Option<u16> = None;
    let mut copied_acc = None;
    let mut next = None;
    let mut end = 0u32;
    for (index, line) in input.lines().enumerate() {
        if line.is_empty() {
            dptr = None;
            copied_acc = None;
            next = None;
            continue;
        }
        let invalid = || format!("invalid instruction on line {}", index + 1);
        let (address, hex) = line.split_once(' ').ok_or_else(invalid)?;
        if address.len() != 4
            || !matches!(hex.len(), 2 | 4 | 6)
            || !address
                .bytes()
                .chain(hex.bytes())
                .all(|b| b.is_ascii_hexdigit())
        {
            return Err(invalid());
        }
        let pc = u16::from_str_radix(address, 16).map_err(|_| invalid())?;
        let mut bytes = [0; 3];
        let bytes = &mut bytes[..hex.len() / 2];
        for (i, b) in bytes.iter_mut().enumerate() {
            *b = u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).map_err(|_| invalid())?;
        }
        if u32::from(pc) < end {
            return Err(invalid());
        }
        end = u32::from(pc) + bytes.len() as u32;
        if end > 0x10000 {
            return Err(invalid());
        }
        if next != Some(pc) {
            dptr = None;
            copied_acc = None;
        }
        // MOV Rn,A immediately followed by MOV B,Rn. MOV B,A saves a
        // machine cycle and preserves both the Rn copy and the flags.
        if let [op @ 0x88..=0x8f, 0xf0] = *bytes {
            if copied_acc == Some(op & 7) {
                edits.push(Edit {
                    pc,
                    old: hex,
                    new: "f5f0",
                });
            }
        }
        copied_acc = match *bytes {
            [op @ 0xf8..=0xff] => Some(op & 7),
            _ => None,
        };
        next = u16::try_from(end).ok();
        dptr = match *bytes {
            [0x90, hi, lo] => {
                let target = u16::from_be_bytes([hi, lo]);
                if XRAM.contains(&target) {
                    if let Some(new) = dptr.and_then(|v| cheaper_load(v, target)) {
                        edits.push(Edit { pc, old: hex, new });
                    }
                    Some(target)
                } else {
                    None
                }
            }
            [0x90, ..] => return Err(invalid()),
            [0xa3] => dptr
                .and_then(|v| v.checked_add(1))
                .filter(|v| XRAM.contains(v)),
            _ if preserves_dptr(bytes) => dptr,
            _ => None,
        };
    }
    Ok(edits)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    if std::env::args().nth(1).as_deref() == Some("pages") {
        for site in pages::solve(&input)? {
            println!("{site:04x}");
        }
        return Ok(());
    }
    for Edit { pc, old, new } in optimize(&input)? {
        println!("{pc:04x} {old} {new}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chains_and_page_carry() {
        let changes = optimize("3100 9004ff\n3103 e0\n3104 fa\n3105 900500\n3108 a3\n3109 900502\n310c 900501\n310f 900501\n").unwrap();
        assert_eq!(
            changes.iter().map(|e| (e.pc, e.new)).collect::<Vec<_>>(),
            [
                (0x3105, "a3"),
                (0x3109, "a3"),
                (0x310c, "1582"),
                (0x310f, "00")
            ]
        );
    }

    #[test]
    fn kill_at_entries_gaps_writes_and_io() {
        for barrier in [
            "\n",
            "3103 120abc\n",
            "3103 858182\n",
            "3103 f583\n",
            "3103 758601\n",
            "3103 8000\n",
            "3103 a5\n",
            "3103 900400\n",
        ] {
            let pc = 0x3103
                + barrier
                    .trim()
                    .split_once(' ')
                    .map_or(0, |(_, s)| s.len() / 2);
            assert!(optimize(&format!("3100 900440\n{barrier}{pc:04x} 900441"))
                .unwrap()
                .is_empty());
        }
        assert!(optimize("3100 900440\n3104 900441").unwrap().is_empty());
        assert!(optimize("3100 900fff\n3103 901000").unwrap().is_empty());
        assert!(optimize("3100 90043f\n3103 900440").unwrap().is_empty());
    }

    #[test]
    fn conditional_fallthrough_and_acc_copy() {
        let changes =
            optimize("3100 900440\n3103 e0\n3104 600e\n3106 900441\n3109 ff\n310a 8ff0").unwrap();
        assert_eq!(changes[0].new, "a3");
        assert_eq!(
            changes[1],
            Edit {
                pc: 0x310a,
                old: "8ff0",
                new: "f5f0"
            }
        );
        for stream in [
            "3100 ff\n3101 8ef0",
            "3100 ff\n\n3101 8ff0",
            "3100 ff\n3102 8ff0",
            "3100 ff\n3101 8f82",
            "3100 900440\n3103 8001\n3105 900441",
        ] {
            assert!(optimize(stream).unwrap().is_empty());
        }
    }

    #[test]
    fn malformed_records() {
        for bad in [
            "abcd 90",
            "ffff 900440",
            "abc0 900440\nabc2 e0",
            "aaaa 0X",
            "aaaa é",
            "aaaa -4",
            "000 00",
        ] {
            assert!(optimize(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn verify_encodings_across_ordinary_xram() {
        for x in XRAM {
            for y in XRAM {
                if let Some(op) = cheaper_load(x, y) {
                    let actual = match op {
                        "00" => x,
                        "a3" => x + 1,
                        "1582" => (x & 0xff00) | u16::from((x as u8).wrapping_sub(1)),
                        "0583" => x + 256,
                        "1583" => x - 256,
                        _ => panic!("missing semantics"),
                    };
                    assert_eq!(actual, y);
                }
            }
        }
    }
}
