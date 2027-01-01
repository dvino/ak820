//! Choose ACALL and AJMP together. Each removes exactly one CSEG byte.
//! Keep PC, PC+2 and target on the same 2 KiB page, avoiding ASlink's
//! ambiguous boundary encodings. Real instruction addresses are verified
//! again after the strict link. Inputs are sorted, non-overlapping sites.

const PAGE: usize = 2048;

#[derive(Clone, Copy, Debug)]
struct Edge {
    site: usize,
    target: usize,
}

impl Edge {
    // With k bytes removed on previous pages and m through this page,
    // the original addresses on page P are [P+k, P+PAGE+m). A selected
    // 3-byte instruction must end *before* that interval ends, so PC+2 of
    // its shortened encoding is also on this page.
    fn start(self) -> usize {
        self.site.min(self.target)
    }

    fn end(self) -> usize {
        (self.site + 4).max(self.target + 1)
    }
}

fn choose(edges: &[Edge]) -> Vec<usize> {
    // State is the total number removed. Future pages depend only on this
    // number, never on the precise choice of sites on the previous pages.
    let mut reachable = vec![0];
    let mut history = Vec::new();
    for page in (0..65536).step_by(PAGE) {
        let mut parent = vec![None; edges.len() + 1];
        // A page can contain at most PAGE/2 shortened instructions. Sort
        // possible endpoints once per page, then reuse them for all states.
        let limit = page + PAGE + reachable[reachable.len() - 1] + PAGE / 2;
        let from = edges.partition_point(|e| e.site < page);
        let end = edges.partition_point(|e| e.site < limit);
        let mut pool: Vec<_> = edges[from..end]
            .iter()
            .filter(|e| e.start() >= page && e.end() <= limit)
            .map(|e| (e.end(), e.start()))
            .collect();
        pool.sort_unstable();
        for &k in reachable.iter().rev() {
            parent[k].get_or_insert(k);
            let start = page + k;
            // The n shortest intervals fit iff the nth endpoint fits.
            // A failed n need not imply failure for a larger n.
            let eligible = pool.iter().filter(|(_, left)| *left >= start);
            for (i, &(need, _)) in eligible.enumerate() {
                let m = k + i + 1;
                if need <= page + PAGE + m {
                    parent[m].get_or_insert(k);
                }
            }
        }
        reachable = (0..parent.len()).filter(|&m| parent[m].is_some()).collect();
        history.push((page, parent));
    }
    let mut m = *reachable.last().expect("zero savings are always reachable");
    let mut result = Vec::with_capacity(m);
    for (page, parent) in history.into_iter().rev() {
        let k = parent[m].expect("reachable state has a predecessor");
        result.extend(
            edges
                .iter()
                .filter(|e| e.start() >= page + k && e.end() <= page + PAGE + m)
                .take(m - k)
                .map(|e| e.site),
        );
        m = k;
    }
    result.sort_unstable();
    result
}

pub fn solve(input: &str) -> Result<Vec<usize>, String> {
    let mut edges = Vec::new();
    let mut prev_end = 0;
    for line in input.lines() {
        let (site, target) = line.split_once(' ').ok_or("expected SITE TARGET")?;
        let parse = |s: &str| usize::from_str_radix(s, 16).map_err(|_| "invalid address");
        let (site, target) = (parse(site)?, parse(target)?);
        if site < prev_end || site > 0xfffd || target > 0xffff {
            return Err("overlapping or invalid address".into());
        }
        prev_end = site + 3;
        edges.push(Edge { site, target });
    }
    let selected = choose(&edges);
    for edge in edges {
        if selected.binary_search(&edge.site).is_err() {
            continue;
        }
        let relocate = |addr| addr - selected.partition_point(|&other| other < addr);
        let pc = relocate(edge.site);
        if pc / PAGE != (pc + 2) / PAGE || pc / PAGE != relocate(edge.target) / PAGE {
            return Err("page assignment is inconsistent".into());
        }
    }
    Ok(selected)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn brute(edges: &[Edge]) -> usize {
        let mut best = 0;
        for mask in 1usize..(1 << edges.len()) {
            let chosen: Vec<_> = edges
                .iter()
                .enumerate()
                .filter(|(i, _)| mask & (1 << i) != 0)
                .map(|(_, e)| e)
                .collect();
            let shift = |addr| addr - chosen.iter().filter(|e| e.site < addr).count();
            if chosen.iter().all(|e| {
                let pc = shift(e.site);
                (pc >> 11) == ((pc + 2) >> 11) && (pc >> 11) == (shift(e.target) >> 11)
            }) {
                best = best.max(chosen.len());
            }
        }
        best
    }

    #[test]
    fn compare_to_exhaustive_search_at_page_edges() {
        let sites = [
            0x701, 0x7f9, 0x7fc, 0x7ff, 0x802, 0x805, 0xffd, 0x1000, 0x1004,
        ];
        let mut state = 17u32;
        for _ in 0..96 {
            let edges: Vec<_> = sites
                .iter()
                .map(|&site| {
                    state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                    Edge {
                        site,
                        target: sites[state as usize % sites.len()],
                    }
                })
                .collect();
            assert_eq!(choose(&edges).len(), brute(&edges), "{edges:?}");
        }
    }

    #[test]
    fn adjacent_pages_and_bad_input() {
        assert_eq!(solve("07fe 0800\n0801 0801\n").unwrap(), vec![0x801]);
        for s in ["0000 0000\n0002 0000", "ffff 0100", "1 10000", "1"] {
            assert!(solve(s).is_err());
        }
    }
}
