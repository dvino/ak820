//! Search legal CSEG orders. The existing page solver selects ACALL/AJMP.
#![forbid(unsafe_code)]

#[path = "../../tools/ak820-opt/src/pages.rs"]
mod pages;

use std::collections::HashMap;
use std::fmt::Write;
use std::io::{self, Read};

type Order = Vec<usize>;

struct Graph {
    base: usize,
    sizes: Order,
    movable: Order,
    previous: Order,
    // Source and destination as (object index, offset before relaxation).
    edges: Vec<[(usize, usize); 2]>,
}

fn numbers(line: Option<&str>) -> Result<Order, String> {
    line.ok_or("incomplete graph")?
        .split_whitespace()
        .map(|w| w.parse().map_err(|_| format!("bad input {w}")))
        .collect()
}

impl Graph {
    fn parse(data: &str) -> Result<Self, String> {
        let mut lines = data.lines();
        let row = numbers(lines.next())?;
        let (&base, sizes) = row.split_first().ok_or("missing address")?;
        let movable = numbers(lines.next())?;
        let previous = numbers(lines.next())?;
        let original: Order = (0..sizes.len()).collect();
        let fixed = |order: &Order| -> Order {
            order
                .iter()
                .copied()
                .filter(|x| !movable.contains(x))
                .collect()
        };
        let mut sorted = previous.clone();
        sorted.sort_unstable();
        if base > 65535
            || sizes.is_empty()
            || sizes.contains(&0)
            || sorted != original
            || fixed(&original) != fixed(&previous)
            || movable.is_empty()
            || movable.iter().any(|&i| i == 0 || i >= sizes.len())
            || movable.windows(2).any(|p| p[0] >= p[1])
        {
            return Err("invalid size, order or movable set".into());
        }
        let mut bounds = vec![base];
        for &len in sizes {
            if len > 65536 - bounds[bounds.len() - 1] {
                return Err("CSEG exceeds the address space".into());
            }
            bounds.push(bounds[bounds.len() - 1] + len);
        }
        let mut edges = Vec::new();
        for line in lines {
            let pair = numbers(Some(line))?;
            if pair.len() != 2 || pair.iter().any(|&pc| pc < base || pc > 65535) {
                return Err("bad CSEG transfer".into());
            }
            let owner = |pc| {
                let i = bounds.partition_point(|&b| b <= pc) - 1;
                (i, pc - bounds[i])
            };
            let (i, off) = owner(pair[0]);
            if i >= sizes.len() || off + 3 > sizes[i] {
                return Err("transfer spans objects".into());
            }
            edges.push([(i, off), owner(pair[1])]);
        }
        if edges.is_empty() {
            return Err("no calls or jumps".into());
        }
        Ok(Self {
            base,
            sizes: sizes.to_vec(),
            movable,
            previous,
            edges,
        })
    }

    fn score(&self, order: &[usize]) -> Result<usize, String> {
        let mut starts = vec![0; order.len() + 1];
        let mut pc = self.base;
        for &i in order {
            starts[i] = pc;
            pc += self.sizes[i];
        }
        // Library code after the last object has a fixed base for this link.
        starts[order.len()] = pc;
        let mut pairs: Vec<_> = self
            .edges
            .iter()
            .map(|e| e.map(|(i, offset)| starts[i] + offset))
            .collect();
        pairs.sort_unstable();
        let mut text = String::with_capacity(pairs.len() * 10);
        for [site, target] in pairs {
            writeln!(text, "{site:x} {target:x}").map_err(|err| err.to_string())?;
        }
        Ok(pages::solve(&text)?.len())
    }

    fn search(&self) -> Result<(), String> {
        let mut cache = HashMap::<Order, usize>::new();
        let mut score = |order: &Order| {
            if let Some(&n) = cache.get(order) {
                return Ok::<usize, String>(n);
            }
            let n = self.score(order)?;
            cache.insert(order.clone(), n);
            Ok(n)
        };
        let mut best = self.previous.clone();
        let mut record = score(&best)?;
        let mut state = 232171u64;
        let mut next = |limit: usize| {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            (state >> 32) as usize % limit
        };
        // Same deterministic search budget for every distinct transfer graph.
        for pass in 0..12 {
            let mut order = match pass % 3 {
                0 => self.previous.clone(),
                1 => best.clone(),
                _ => (0..self.sizes.len()).collect(),
            };
            let mut movers = self.movable.clone();
            for i in 0..movers.len() {
                movers.swap(i, next(i + 1));
            }
            for &object in movers.iter().take(pass % (movers.len() + 1)) {
                let at = order
                    .iter()
                    .position(|&i| i == object)
                    .ok_or("lost object")?;
                order.remove(at);
                order.insert(1 + next(order.len()), object);
            }
            let mut value = score(&order)?;
            for _ in 0..4 {
                let before = value;
                for &object in &movers {
                    let mut trial = order.clone();
                    let at = trial
                        .iter()
                        .position(|&i| i == object)
                        .ok_or("lost object")?;
                    trial.remove(at);
                    for i in (1..=trial.len()).rev() {
                        if i == at {
                            continue;
                        }
                        trial.insert(i, object);
                        let n = score(&trial)?;
                        if n > value {
                            value = n;
                            order.clone_from(&trial);
                        }
                        trial.remove(i);
                    }
                }
                if value == before {
                    break;
                }
            }
            if value > record {
                best = order;
                record = value;
            }
        }
        println!("{record} {}", cache.len());
        println!(
            "{}",
            best.iter()
                .map(usize::to_string)
                .collect::<Vec<_>>()
                .join(" ")
        );
        Ok(())
    }
}

fn main() -> Result<(), String> {
    let mut text = String::new();
    io::stdin()
        .read_to_string(&mut text)
        .map_err(|e| e.to_string())?;
    Graph::parse(&text)?.search()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn move_onto_the_same_page() {
        let g = Graph::parse("2048 100 2000 50\n2\n0 1 2\n2050 4148").unwrap();
        assert_eq!(g.score(&[0, 1, 2]), Ok(0));
        assert_eq!(g.score(&[0, 2, 1]), Ok(1));
    }
    #[test]
    fn reject_invalid_orders_and_inputs() {
        let case = "2048 100 2000 50\n2\n0 1 2\n2050 4148";
        for bad in ["0 2 2", "0 1 3", "1 0 2", "2 1 0"] {
            assert!(Graph::parse(&case.replace("0 1 2", bad)).is_err());
        }
        for bad in ["2147 4148", "2046 4148", "2050 65536", "2050"] {
            assert!(Graph::parse(&case.replace("2050 4148", bad)).is_err());
        }
        assert!(Graph::parse(&case.replace("\n2\n", "\n0\n")).is_err());
    }
}
