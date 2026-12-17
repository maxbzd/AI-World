//! Current projections only. The appeals desk can recover the placement
//! under review but never a withdrawn, inaccessible or personally muted origin.
use super::*;
use serde_json::{Value, json};

const PAGE: usize = 40;
#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum View {
    Clubs {
        #[serde(default)]
        after: Club,
    },
    Wall {
        group: Club,
        #[serde(default)]
        after: Seq,
    },
    Item {
        group: Club,
        item: Seq,
    },
    Desk {
        group: Club,
        #[serde(default)]
        after: Seq,
    },
    Case {
        group: Club,
        case: Seq,
    },
}

fn ruling(r: Ruling) -> Value {
    json!({"event":r.seq,"team_version":r.team,"finding":r.finding,"removed":r.finding.removes(),
        "explanation":r.finding.explanation()})
}
impl Board {
    fn card(&self, w: &World, id: Member, g: Club, n: Seq, review: Option<Seq>) -> Option<Value> {
        let item = self.accessible(w, id, n, w.now, review)?;
        if item.group != g {
            return None;
        }
        let mut card = json!({"event":n,"group":g,"author":item.author,"minute":item.at.0,
            "rules_version":item.version,"policy":item.policy});
        match &item.body {
            Body::Note(text) => card["text"] = json!(text),
            Body::Quote(src) => {
                let note = &self.items[src];
                let Body::Note(text) = &note.body else {
                    return None;
                };
                card["source"] =
                    json!({"group":note.group,"event":src,"author":note.author,"text":text});
            }
        }
        Some(card)
    }
    fn case_card(&self, w: &World, id: Member, g: Club, seq: Seq) -> Option<Value> {
        let (c, item) = self.case_for(w, id, g, seq, w.now).ok()?;
        let source_author = match item.body {
            Body::Quote(s) => Some(self.items[&s].author),
            _ => None,
        };
        let neutral = self.moderator(g, id)
            && c.reporter != id
            && item.author != id
            && source_author != Some(id)
            && !c.first.is_some_and(|r| r.by == id);
        let challenge = c.first.is_some_and(|r| {
            if r.finding.removes() {
                item.author == id
            } else {
                c.reporter == id
            }
        });
        Some(
            json!({"case":seq,"item":self.card(w,id,g,c.item,Some(seq))?,"complaint":c.complaint,
          "first":c.first.map(ruling),"appeal":c.appeal,"review":c.review.map(ruling),
          "can_decide":neutral && c.first.is_none(),"can_review":neutral && c.appeal.is_some() && c.review.is_none(),
          "can_appeal":challenge && c.appeal.is_none(),"can_cancel":c.reporter==id && c.first.is_none()}),
        )
    }
    pub(super) fn view(&self, w: &World, id: Member, view: View) -> Check<Value> {
        require(adult(w, id, w.now), DENY)?;
        let inside = |g| require(member(w, g, id, w.now), DENY);
        match view {
            View::Clubs { after } => {
                let clubs:Vec<_>=w.groups.values().filter(|g|g.id>after && member(w,g.id,id,w.now)).take(PAGE)
                    .map(|g|json!({"group":g.id,"name":g.name,"chair":g.chair().filter(|&c|member(w,g.id,c,w.now)), "members":electorate(w,g.id,w.now)})).collect();
                Ok(json!({"clubs":clubs}))
            }
            View::Wall { group: g, after } => {
                inside(g)?;
                let items: Vec<_> = self
                    .items
                    .range((std::ops::Bound::Excluded(after), std::ops::Bound::Unbounded))
                    .filter_map(|(&seq, _)| self.card(w, id, g, seq, None))
                    .take(PAGE)
                    .collect();
                let current = self.current.get(&g).map(
                    |c| json!({"version":c.version,"policy":c.policy,"moderators":c.moderators}),
                );
                let candidate=self.proposals.get(&g).map(|p|json!({"proposal":p.charter.version,"policy":p.charter.policy,
                    "moderators":p.charter.moderators,"electors":p.electors.len(),"votes":p.votes.len(),
                    "my_vote":p.votes.get(&id),"stale":p.electors!=electorate(w,g,w.now)}));
                Ok(
                    json!({"charter":current,"candidate":candidate,"items":items,
                    "minutes_today":self.used(id,w.now)}),
                )
            }
            View::Item { group, item } => self.card(w, id, group, item, None).ok_or(DENY),
            View::Desk { group, after } => {
                inside(group)?;
                let cases: Vec<_> = self
                    .cases
                    .range((std::ops::Bound::Excluded(after), std::ops::Bound::Unbounded))
                    .filter_map(|(&seq, _)| self.case_card(w, id, group, seq))
                    .take(PAGE)
                    .collect();
                Ok(json!({"cases":cases}))
            }
            View::Case { group, case } => self.case_card(w, id, group, case).ok_or(DENY),
        }
    }
}
