//! Only in a throwaway joint build: #92 resolution plus #95 admission.
//! The caller here is a trusted host with a pre-authenticated principal.
use crate::{
    attention::{Command, Device, Endpoint, Intent, Record as Slot, Use},
    events::Event,
    hosting::*,
    registry::{Access as Lookup, Details, ObjectRef, Owner, Resolution},
    sim::Sim,
};

impl Sim {
    pub fn joint106(
        &mut self,
        world_id: &str,
        principal: Principal,
        site: &ObjectRef,
        request: Request,
    ) -> anyhow::Result<Option<Outcome>> {
        let actor = match principal {
            Principal::Resident(id) => Some(id),
            _ => None,
        };
        let resolved =
            self.read_registry(Lookup::Enabled { world_id, actor }, |dir| dir.resolve(site))?;
        let Resolution::Open { card } = resolved else {
            return Ok(None);
        };
        let (Details::Site { site_id, .. }, Some(Owner::Resident(owner_id)), Some(version)) =
            (card.details, card.owner, card.target.version)
        else {
            return Ok(None);
        };
        let access = Access::Authorized(Grant {
            world_id,
            principal,
            site_id,
            owner_id,
            version,
            revision: self.world.journal_revision,
            minute: self.world.now.0,
        });
        self.host_site_with(access, request, |before, effect| {
            let Some(actor) = actor else {
                return Ok(None);
            };
            // Validate the real time reservation against the exact candidate
            // state. Never call attend(), which would commit a second time.
            let mut w = before.clone();
            w.apply(w.now, effect);
            let ask = Intent {
                actor,
                world_id: world_id.into(),
                expected_revision: w.journal_revision,
                expected_minute: w.now.0,
                request_id: format!("hosting-slot:{}", w.journal_revision),
                command: Command::Use {
                    // Explicit synthetic browser-client ID, NOT a site or product ID.
                    app_id: 770106,
                    endpoint: Endpoint {
                        owner: actor,
                        device: Device::Phone,
                    },
                    activity: Use::Open,
                    duration_minutes: 1,
                },
            };
            w.attention_check(world_id, &ask)
                .map_err(|_| Reason::Busy)?;
            let row = Slot::new(ask);
            w.check_attention_record(w.now, w.journal_revision + 1, &row)
                .map_err(|_| Reason::Busy)?;
            Ok(Some(Event::Attention {
                record: Box::new(row),
            }))
        })
        .map(Some)
    }
}
