//! "Tide lamps": bringing each column to dawn also advances the next.
//! The triangular rule means every well-formed board has a unique shortest
//! multiset of strokes modulo four (at most nine). Order is up to the player.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(transparent)]
pub struct Board(pub [u8; 3]);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Verdict {
    Dawn,
    Jammed,
    Dusk,
}

impl Board {
    pub(super) fn valid(&self) -> bool {
        self.0 != [0; 3] && self.0.iter().all(|x| *x < 4)
    }
    pub(super) fn needs(&self, switch: u8) -> bool {
        let mut carry = 0;
        for (i, x) in self.0.iter().enumerate() {
            carry = (8 - *x - carry) % 4;
            if i == switch as usize {
                return carry != 0;
            }
        }
        false
    }
    pub(super) fn run(self, moves: &[u8], jam: Option<u8>) -> Result<Verdict, &'static str> {
        if moves.is_empty() || moves.len() > 9 || moves.iter().any(|m| *m > 2) {
            return Err("invalid_moves");
        }
        let mut lamps = self.0;
        for &m in moves {
            if Some(m) == jam {
                return Ok(Verdict::Jammed);
            }
            for x in lamps.iter_mut().skip(m as usize).take(2) {
                *x = (*x + 1) % 4;
            }
            if lamps == [0; 3] {
                return Ok(Verdict::Dawn);
            }
        }
        Ok(Verdict::Dusk)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn all_nonempty_boards_have_a_solution_and_each_required_jam_blocks_it() {
        for n in 1..64 {
            let b = Board([n % 4, n / 4 % 4, n / 16]);
            let mut solutions = 0;
            for a in 0..4 {
                for c in 0..4 {
                    for d in 0..4 {
                        if [(b.0[0] + a) % 4, (b.0[1] + a + c) % 4, (b.0[2] + c + d) % 4] != [0; 3]
                        {
                            continue;
                        }
                        let m: Vec<_> = (0..a)
                            .map(|_| 0)
                            .chain((0..c).map(|_| 1))
                            .chain((0..d).map(|_| 2))
                            .collect();
                        assert_eq!(b.run(&m, None), Ok(Verdict::Dawn));
                        for switch in 0..3 {
                            assert_eq!(b.needs(switch), m.contains(&switch));
                            assert_eq!(
                                b.run(&m, Some(switch)).unwrap() == Verdict::Jammed,
                                b.needs(switch)
                            );
                        }
                        solutions += 1;
                    }
                }
            }
            assert_eq!(solutions, 1);
        }
    }
}
