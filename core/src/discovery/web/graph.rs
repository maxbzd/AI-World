//! Rank an authorized snapshot. Pages and sites have separate identities.
//! The same machinery handles author channels (R6) and standalone sites.
use super::Order;
use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet, VecDeque};

pub(super) struct Node<S, K> {
    pub site: S,
    pub likes: u32,
    pub links: BTreeSet<K>,
}

pub(super) struct Graph<K> {
    // Actual links are still traversable even when their ranking weight is zero.
    pub incoming: BTreeMap<K, Vec<K>>,
    pub votes: BTreeMap<K, usize>,
}

// Kosaraju, explicit stacks: a long chain of publications is not a call stack.
fn components<S: Copy + Ord>(
    edges: &BTreeMap<S, BTreeSet<S>>,
    back: &BTreeMap<S, BTreeSet<S>>,
) -> BTreeMap<S, S> {
    let mut visited = BTreeSet::new();
    let mut finish = Vec::new();
    for &start in edges.keys() {
        let mut stack = vec![(start, false)];
        while let Some((site, done)) = stack.pop() {
            if done {
                finish.push(site);
            } else if visited.insert(site) {
                stack.push((site, true));
                stack.extend(edges[&site].iter().map(|&next| (next, false)));
            }
        }
    }
    visited.clear();
    let mut group = BTreeMap::new();
    for root in finish.into_iter().rev() {
        let mut todo = vec![root];
        while let Some(site) = todo.pop() {
            if visited.insert(site) {
                group.insert(site, root);
                todo.extend(&back[&site]);
            }
        }
    }
    group
}

impl<K: Clone + Ord> Graph<K> {
    pub fn build<S: Copy + Ord>(docs: &BTreeMap<K, Node<S, K>>) -> Self {
        let mut incoming = BTreeMap::<K, Vec<K>>::new();
        let mut edges = BTreeMap::<S, BTreeSet<S>>::new();
        let mut back = BTreeMap::<S, BTreeSet<S>>::new();
        for (from, src) in docs {
            for to in &src.links {
                let Some(dst) = docs.get(to) else { continue };
                if to == from {
                    continue;
                }
                incoming.entry(to.clone()).or_default().push(from.clone());
                edges.entry(src.site).or_default().insert(dst.site);
                edges.entry(dst.site).or_default();
                back.entry(dst.site).or_default().insert(src.site);
                back.entry(src.site).or_default();
            }
        }
        let group = components(&edges, &back);
        let votes = incoming
            .iter()
            .map(|(to, sources)| {
                let own = group[&docs[to].site];
                let independent = sources
                    .iter()
                    .map(|src| group[&docs[src].site])
                    .filter(|&v| v != own)
                    .collect::<BTreeSet<_>>();
                (to.clone(), independent.len())
            })
            .collect();
        Self { incoming, votes }
    }

    pub fn rank<S: Copy + Ord>(
        &self,
        docs: &BTreeMap<K, Node<S, K>>,
        eligible: impl Fn(&K) -> bool,
        order: Order,
        limit: usize,
    ) -> Vec<K> {
        let mut sorted: Vec<_> = docs.keys().filter(|k| eligible(k)).cloned().collect();
        sorted.sort_unstable_by_key(|k| {
            Reverse((
                self.votes.get(k).copied().unwrap_or(0),
                docs[k].likes,
                k.clone(),
            ))
        });
        if let Order::Rotate(offset) = order {
            // Stable site order, not post order. Every first ticket is spent
            // before any site gets a second. Rotation does not modify the RNG.
            let mut by_site = BTreeMap::<S, VecDeque<K>>::new();
            for k in sorted.drain(..) {
                by_site.entry(docs[&k].site).or_default().push_back(k);
            }
            let mut slots: VecDeque<_> = by_site.into_values().collect();
            if !slots.is_empty() {
                slots.rotate_left((offset % slots.len() as u64) as usize);
            }
            while sorted.len() < limit {
                let Some(mut slot) = slots.pop_front() else {
                    break;
                };
                sorted.push(slot.pop_front().unwrap());
                if !slot.is_empty() {
                    slots.push_back(slot);
                }
            }
        }
        sorted.truncate(limit);
        sorted
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_four_site_graphs_against_reachability_oracle() {
        // Independent control: transitive closure, no DFS, finish orders or
        // component bookkeeping shared with production. Twelve directed edges.
        for mask in 0..4096 {
            let mut next = 0;
            let mut reach = [[false; 4]; 4];
            let mut docs = BTreeMap::new();
            for (a, row) in reach.iter_mut().enumerate() {
                let mut links = BTreeSet::new();
                for (b, r) in row.iter_mut().enumerate() {
                    if a == b {
                        *r = true;
                        continue;
                    }
                    *r = mask & (1 << next) != 0;
                    if *r {
                        links.insert(b);
                    }
                    next += 1;
                }
                docs.insert(
                    a,
                    Node {
                        site: a,
                        likes: 0,
                        links,
                    },
                );
            }
            for k in 0..4 {
                for i in 0..4 {
                    for j in 0..4 {
                        reach[i][j] |= reach[i][k] && reach[k][j];
                    }
                }
            }
            let g = Graph::build(&docs);
            for dst in 0..4 {
                let mut reps = BTreeSet::new();
                for src in 0..4 {
                    if docs[&src].links.contains(&dst) && !reach[dst][src] {
                        reps.insert((0..4).find(|&j| reach[src][j] && reach[j][src]).unwrap());
                    }
                }
                assert_eq!(
                    g.votes.get(&dst).copied().unwrap_or(0),
                    reps.len(),
                    "mask={mask}, dst={dst}"
                );
            }
        }
    }
}
