//! Identity policies for existing social accounts. No user store, follower graph,
//! cached permissions or alternate clock. The optional #81 adapter lives under
//! social/accounts; the R6 resident-identity model is unrelated.
use crate::model::{BusinessId, PostId};
use serde::{Deserialize, Serialize};

/// A workspace belongs to the current actor, not the target of a message.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Space {
    Personal,
    Work,
}

impl Space {
    /// Personal ownership is the only route to the personal workspace.
    /// Editing a resident's channel is a work assignment, not ownership.
    pub fn for_actor(owns_personally: bool) -> Self {
        if owns_personally {
            Self::Personal
        } else {
            Self::Work
        }
    }
}

/// Lifecycle of a single *existing* Editor grant. This value replaces the
/// registry's unit set value. A past grant remains replayable, not reusable.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mandate {
    Active,
    Ended,
}

impl Mandate {
    pub fn employment_ended(&mut self, issuer: Option<BusinessId>, left: BusinessId) {
        if issuer == Some(left) {
            *self = Self::Ended;
        }
    }
}

/// Locator only. A caller must still authenticate and revalidate live access.
/// Never use a display label, handle, seed or working-directory path as a key.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProfileRef {
    pub world_id: String,
    pub app_id: u64,
    pub account_id: u64,
}

/// Retain this instead of an owner, text, display name or cached authorization.
/// A successful resolution identifies the current alias, not who operates it.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Notice {
    pub source: ProfileRef,
    pub post_id: PostId,
}

/// Allowlist for public discovery. Even a first-party caller gets no private
/// fields here. The handle is the one string explicitly chosen for discovery.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct Alias {
    pub profile: ProfileRef,
    pub handle: String,
}

/// Search only the public, canonical handle; never use a resident's name,
/// owner ID, biography or list of editors as extra discovery terms.
pub fn handle_prefix(query: &str) -> Option<String> {
    let q = query.trim();
    let q = q.strip_prefix('@').unwrap_or(q);
    ((1..=32).contains(&q.len())
        && q.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-')))
    .then(|| q.to_ascii_lowercase())
}

/// A descending keyset window. "before" is not proof of access. Every page
/// is freshly authorized by the caller; never send rows for a different actor.
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct Window<T> {
    pub world_id: String,
    pub revision: u64,
    pub rows: Vec<T>,
    pub before: Option<u64>,
}

impl<T> Window<T> {
    /// Use only with filtered, descending, distinct, world-scoped keys.
    /// Reads at most limit + 1 visible rows. The adapter sets its own cap.
    pub fn collect(
        world_id: &str,
        revision: u64,
        limit: usize,
        rows: impl Iterator<Item = (u64, T)>,
    ) -> Option<Self> {
        if limit == 0 {
            return None;
        }
        let mut rows = rows;
        let mut page = Vec::new();
        let mut last = None;
        for (key, row) in rows.by_ref().take(limit) {
            last = Some(key);
            page.push(row);
        }
        let before = rows.next().and(last);
        Some(Self {
            world_id: world_id.into(),
            revision,
            rows: page,
            before,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn leave_matches_the_issuing_company_not_the_numeric_owner_alone() {
        let mut company = Mandate::Active;
        let mut personal = Mandate::Active;
        let mut other = Mandate::Active;
        for _ in 0..2 {
            company.employment_ended(Some(1), 1);
            personal.employment_ended(None, 1);
            other.employment_ended(Some(2), 1);
        }
        assert_eq!(
            (company, personal, other),
            (Mandate::Ended, Mandate::Active, Mandate::Active)
        );
        assert_eq!(Space::for_actor(false), Space::Work);
        assert_eq!(Space::for_actor(true), Space::Personal);
    }

    #[test]
    fn pseudonym_is_not_a_full_profile_or_a_reusable_capability() {
        let alias = Alias {
            profile: ProfileRef {
                world_id: "s".into(),
                app_id: 6,
                account_id: 77,
            },
            handle: "evening".into(),
        };
        let expected = serde_json::json!({"world_id":"s","app_id":6,"account_id":77});
        assert_eq!(
            serde_json::to_value(&alias).unwrap(),
            serde_json::json!({
                "profile":expected,"handle":"evening"
            })
        );
        let mut n = serde_json::json!({"source":expected,"post_id":8});
        assert!(serde_json::from_value::<Notice>(n.clone()).is_ok());
        n["source"]["owner_id"] = 9.into();
        assert!(serde_json::from_value::<Notice>(n).is_err());
        for invalid in [
            "",
            "@",
            "@@me",
            "two words",
            "Ё",
            "*",
            "%",
            "/",
            "name\nother",
        ] {
            assert_eq!(handle_prefix(invalid), None);
        }
        assert_eq!(handle_prefix(" @PEN-NAME.2_ "), Some("pen-name.2_".into()));
        assert_eq!(handle_prefix(&"a".repeat(33)), None);
    }

    #[test]
    fn page_cursor_is_last_returned_id_not_the_first_excluded_one() {
        let visible = || (1..=9).rev().filter(|x| x % 2 == 1).map(|id| (id, id));
        let a = Window::collect("s", 30, 2, visible()).unwrap();
        assert_eq!(a.rows, [9, 7]);
        assert_eq!(a.before, Some(7));
        let b = Window::collect("s", 31, 3, visible().filter(|p| p.0 < a.before.unwrap())).unwrap();
        assert_eq!(b.rows, [5, 3, 1]);
        assert_eq!(b.before, None);
        assert!(Window::collect("s", 30, 0, visible()).is_none());
    }
}
