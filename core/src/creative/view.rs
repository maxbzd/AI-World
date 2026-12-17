use super::*;
use serde_json::{Value, json};

pub(super) fn snapshot(w: &World, scope: &str, actor: Option<u32>, check_only: bool) -> Value {
    let hub = &w.creative;
    let mut result =
        json!({"world_id":scope,"actor":actor,"revision":w.journal_revision,"minute":w.now.0});
    if check_only {
        return result;
    }
    // A synthetic local roster for the explicit God-mode chooser; not a list
    // of collaborators, followers or people who accepted an invitation.
    result["people"] = json!(
        w.residents
            .values()
            .filter(|r| active(w, r.id, w.now))
            .map(|r| json!({"id":r.id,"name":r.name}))
            .collect::<Vec<_>>()
    );
    let mut cases = Vec::new();
    let mut drafts = Vec::new();
    let mut unavailable = Vec::new();
    let mut profiles = BTreeMap::<u32, Vec<i64>>::new();
    let mut shots = Vec::new();
    for (&id, board) in &hub.boards {
        if board.retired {
            continue;
        }
        let party = actor.is_some_and(|a| board.party(a));
        if board.draft() && !party {
            continue;
        }
        let blocks: Option<Vec<_>> = board
            .blocks
            .iter()
            .map(|x| resolve(w, scope, x.author, x.source, w.now))
            .collect();
        let Some(blocks) = blocks else {
            // No labels or old permissions. A participant may still withdraw.
            if party {
                unavailable.push(id)
            }
            continue;
        };
        let mut members = Vec::new();
        for (&person, credit) in &board.members {
            members.push(
                json!({"id":person,"name":w.residents[&person].name,"role":credit.role,
                               "contact":credit.contact}),
            );
            if board.release.is_some() {
                profiles.entry(person).or_default().push(id);
                if let Some(src) = credit.shot {
                    shots.push(json!({"board":id,"author":person,"source":src}));
                }
            }
        }
        let mut row = json!({"id":id,"title":board.title,"owner":board.owner,"layout":board.layout,
                           "blocks":blocks,"members":members,"release":board.release});
        if board.draft() {
            row["partner"] = json!(board.partner);
            row["ready"] = json!(board.ready());
            drafts.push(row);
        } else {
            cases.push(row);
        }
    }
    result["cases"] = json!(cases);
    result["profiles"] = json!(profiles);
    result["shots"] = json!(shots);
    if let Some(a) = actor {
        let mut stock: Vec<_> = hub
            .art
            .iter()
            .filter(|(_, x)| x.author == a)
            .map(|(&id, _)| Source::Tile { id })
            .chain(
                w.residents[&a]
                    .works
                    .iter()
                    .map(|x| Source::Work { id: x.id }),
            )
            .filter(|x| !hub.occupied(a, *x))
            .filter_map(|x| resolve(w, scope, a, x, w.now))
            .take(128)
            .collect();
        stock.sort_by_key(|x| x.title.clone());
        result["materials"] = json!(stock);
        result["drafts"] = json!(drafts);
        result["unavailable"] = json!(unavailable);
        result["letters"] = json!(hub.invitations.iter().rev()
            .filter(|(_,l)|(l.from==a || l.to==a) && eligible(w,l.from,w.now)
                && eligible(w,l.to,w.now) && cases.iter().any(|c|c["id"]==l.board))
            .map(|(id,l)|json!({"id":id,"board":l.board,"from":l.from,"to":l.to,"status":l.status}))
            .take(128).collect::<Vec<_>>());
    }
    result
}
