use super::*;
use crate::{model::Work, time::MIN_PER_DAY, world::Resident};
use anyhow::{Context, bail};

fn valid_text(s: &str, max: usize) -> bool {
    !s.trim().is_empty() && s.chars().count() <= max && !s.chars().any(char::is_control)
}

pub(super) fn person(w: &World, id: u32, now: SimTime) -> Result<&Resident> {
    w.residents
        .get(&id)
        .filter(|r| !r.real && r.alive && r.age(now) >= 18)
        .context("unavailable resident")
}

pub(super) fn published(w: &World, author: u32, work: u32, now: SimTime) -> Result<&Work> {
    let mut matches = person(w, author, now)?
        .works
        .iter()
        .filter(|item| item.id == work);
    let film = matches.next().context("published film required")?;
    ensure!(
        matches.next().is_none() && film.kind == "film" && film.published.is_some_and(|p| p <= now),
        "unique published film required"
    );
    Ok(film)
}

fn rights(r: &Window, now: SimTime) -> Result<()> {
    ensure!(
        r.premiere >= now && r.until > r.premiere && r.until <= SimTime::from_ymd(9999, 12, 31),
        "invalid window"
    );
    ensure!((0..=1_000_000).contains(&r.price_minor), "invalid price");
    Ok(())
}

fn episode(c: &Cinema, ch: &Chapter, author: u32) -> Result<()> {
    ensure!(
        (1..=999).contains(&ch.season)
            && (1..=999).contains(&ch.episode)
            && valid_text(&ch.series_title, 80),
        "invalid chapter"
    );
    let Some(anchor) = ch.series_id else {
        ensure!(ch.season == 1 && ch.episode == 1, "first chapter required");
        return Ok(());
    };
    let root = c
        .titles
        .get(&anchor)
        .filter(|x| x.author == author)
        .and_then(|m| m.chapter.as_ref())
        .context("unknown series")?;
    ensure!(
        root.series_id == Some(anchor) && root.series_title == ch.series_title,
        "series mismatch"
    );
    ensure!(
        !c.titles
            .values()
            .filter_map(|t| t.chapter.as_ref())
            .any(|old| old.series_id == ch.series_id
                && (old.season, old.episode) == (ch.season, ch.episode)),
        "occupied episode"
    );
    Ok(())
}

impl Title {
    pub(super) fn window(&self, link: Link, now: SimTime) -> Result<&Window> {
        let grant = self
            .grants
            .get(&link.service)
            .filter(|g| g.seq == link.license_seq)
            .context("license changed")?;
        let window = grant.window.as_ref().context("withdrawn")?;
        ensure!(now >= window.premiere, "before premiere");
        ensure!(now < window.until, "expired");
        Ok(window)
    }
    pub(super) fn at(&self, who: u32) -> i64 {
        self.positions.get(&who).copied().unwrap_or(0)
    }
}

fn time_slot(w: &World, r: &Resident, now: SimTime, end: SimTime) -> Result<()> {
    ensure!(life::available(r, now), "not available");
    let p = w.paths.get(&r.id);
    ensure!(
        !p.is_some_and(
            |p| p.last_session.is_some_and(|t| now.0 - t.0 < MIN_PER_DAY)
                || p.pending.is_some()
                || p.booking
                    .as_ref()
                    .is_some_and(|b| b.when < end && b.when.plus_minutes(90) > now)
        ),
        "busy"
    );
    // R6 schedules specify daily minutes, not shift start. Reserve a
    // conservative 09:00 block and avoid crossing into a different day.
    let work = r.occupation.as_ref().map_or_else(
        || {
            if now.weekday() < 5 && r.profession.is_some() {
                480
            } else {
                0
            }
        },
        |job| job.schedule.minutes(now),
    );
    let minutes = work
        + if r.studying.is_some() && now.weekday() < 5 {
            150
        } else {
            0
        };
    let start = now.minute_of_day();
    let finish = start + (end.0 - now.0);
    ensure!(
        finish <= MIN_PER_DAY && (minutes == 0 || finish <= 540 || start >= 540 + minutes),
        "work or day boundary"
    );
    Ok(())
}

fn can_pay(w: &World, viewer: &Resident, movie: &Title, amount: i64, now: SimTime) -> Result<()> {
    if amount == 0 {
        return Ok(());
    }
    ensure!(viewer.cash_minor >= amount, "insufficient funds");
    ensure!(
        person(w, movie.author, now)?
            .cash_minor
            .checked_add(amount)
            .is_some()
            && published(w, movie.author, movie.work_id, now)?
                .income_minor
                .checked_add(amount)
                .is_some(),
        "amount overflow"
    );
    Ok(())
}

pub(super) fn plan(w: &World, q: &Request, seq: Id, now: SimTime) -> Result<Receipt> {
    let c = &w.cinema;
    let who = q.actor;
    ensure!(
        (1..=MAX_SEQ).contains(&seq) && q.expected_revision == seq - 1 && q.expected_minute == now,
        "stale request"
    );
    ensure!(
        valid_text(&q.request_id, 96) && valid_text(&q.world_id, 96),
        "invalid request"
    );
    ensure!(!c.requests.contains_key(&q.request_id), "duplicate");
    let actor = person(w, who, now)?;
    ensure!(
        life::available(actor, now)
            || matches!(
                q.action,
                Action::Cancel { .. } | Action::RemoveReview { .. }
            ),
        "not available"
    );
    if let Action::Release {
        work_id,
        minutes,
        chapter,
        service,
        window,
    } = &q.action
    {
        published(w, who, *work_id, now)?;
        ensure!((4..=240).contains(minutes), "duration");
        ensure!(
            !c.titles
                .values()
                .any(|t| (t.author, t.work_id) == (who, *work_id)),
            "already enrolled"
        );
        if let Some(ch) = chapter {
            episode(c, ch, who)?;
        }
        rights(window, now)?;
        return Ok(Receipt {
            seq,
            link: Link {
                title_id: seq,
                service: *service,
                license_seq: seq,
            },
            author: who,
            work_id: *work_id,
            position: 0,
            cost_minutes: 0,
            amount_minor: 0,
            completed: false,
        });
    }

    let pending = |source: &Id| {
        c.pending
            .get(&who)
            .filter(|p| p.seq == *source)
            .context("no matching session")
    };
    let link = match &q.action {
        Action::Start { link, .. } | Action::Review { link, .. } => *link,
        Action::License {
            title_id, service, ..
        } => Link {
            title_id: *title_id,
            service: *service,
            license_seq: seq,
        },
        Action::Cancel { start_seq } | Action::Confirm { start_seq } => pending(start_seq)?.link,
        Action::RemoveReview { title_id } => {
            c.titles
                .get(title_id)
                .and_then(|f| f.reviews.get(&who))
                .context("absent review")?
                .2
        }
        Action::Release { .. } => unreachable!(),
    };
    let title = c.titles.get(&link.title_id).context("unavailable title")?;
    let mut out = Receipt {
        seq,
        link,
        author: title.author,
        work_id: title.work_id,
        position: title.at(who),
        cost_minutes: 0,
        amount_minor: 0,
        completed: false,
    };
    // Both are explicit exits even if a license was lost in the meantime.
    if matches!(
        q.action,
        Action::RemoveReview { .. } | Action::Cancel { .. }
    ) {
        return Ok(out);
    }
    published(w, title.author, title.work_id, now)?;
    match &q.action {
        Action::License {
            previous,
            service,
            window,
            ..
        } => {
            ensure!(who == title.author, "owner only");
            let old = title.grants.get(service);
            ensure!(old.map(|r| r.seq) == *previous, "stale license");
            if let Some(r) = window {
                rights(r, now)?;
                ensure!(
                    old.and_then(|g| g.window.as_ref()) != Some(r),
                    "same license"
                );
            } else {
                ensure!(old.is_some_and(|g| g.window.is_some()), "already withdrawn");
            }
        }
        Action::Start {
            minutes,
            quoted_minor,
            ..
        } => {
            ensure!(
                title.author != who && !c.pending.contains_key(&who),
                "wrong viewer or unfinished session"
            );
            let grant = title.window(link, now)?;
            ensure!(grant.price_minor == *quoted_minor, "price changed");
            ensure!(
                (1..=180).contains(minutes) && out.position + minutes <= title.minutes,
                "length or completed"
            );
            let end = now.plus_minutes(*minutes);
            ensure!(end < grant.until, "insufficient window");
            time_slot(w, actor, now, end)?;
            can_pay(w, actor, title, grant.price_minor, now)?;
            out.cost_minutes = *minutes;
        }
        Action::Confirm { start_seq } => {
            let p = pending(start_seq)?;
            let window = title.window(link, now)?;
            ensure!(now >= p.end, "too early");
            ensure!(life::available(actor, now), "not available");
            out.position += p.minutes;
            ensure!(out.position <= title.minutes, "invalid position");
            if out.position == title.minutes {
                can_pay(w, actor, title, window.price_minor, now)?;
                out.amount_minor = window.price_minor;
                out.completed = true;
            }
        }
        Action::Review { stars, text, .. } => {
            title.window(link, now)?;
            ensure!(
                out.position == title.minutes && title.completed_on.get(&who) == Some(&link),
                "finish before review"
            );
            ensure!(
                (1..=5).contains(stars) && valid_text(text, 180),
                "invalid review"
            );
        }
        _ => bail!("unexpected action"),
    }
    Ok(out)
}
