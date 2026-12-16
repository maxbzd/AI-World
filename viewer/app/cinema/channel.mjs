// Read-only join of the current #84 channel and the public #125 catalog.
// The host supplies its saved binding and fresh snapshots, not a browser
// search result. No account construction or permission cache here.
export function channelFilm({ formats, state, viewer, catalog, binding }) {
  if (!binding || !catalog?.simulation || !state?.enabled ||
      catalog.world_id !== state.world_id || binding.world_id !== state.world_id ||
      catalog.now !== state.now || state.revision !== catalog.revision ||
      !Array.isArray(catalog.cards) || binding.link?.service !== 'youtube') return null;
  const app = formats.service(state, binding.app_id);
  if (app?.service_key !== 'youtube') return null;
  // material, not the raw post, decides viewer/account access, expiry,
  // moderation, blocks and group visibility every time.
  const post = formats.material(state, viewer, binding.app_id, binding.post_id);
  if (!post || post.format !== 'long_video' || post.stage !== undefined ||
      post.account_id !== binding.account_id || post.origin_post_id !== null) return null;
  const owner = formats.account(state, post.account_id);
  if (owner?.owner_kind !== 'resident') return null;
  const matches = catalog.cards.filter(c => c.available &&
    c.link.service === 'youtube' && c.link.title_id === binding.link.title_id &&
    c.link.license_seq === binding.link.license_seq && c.channel_owner === owner.owner_id &&
    c.work_id === binding.work_id && c.minutes === post.duration_minutes &&
    c.window.premiere <= state.now && state.now < c.window.until);
  if (matches.length !== 1) return null;
  const film = matches[0];
  // Episode metadata is a consistency check, never a lookup by title.
  // #84 has no season id: use one playlist per actual season.
  if (film.chapter) {
    if (film.chapter.episode !== post.episode ||
        post.series !== seasonName(film.chapter)) return null;
  } else if (post.series !== undefined || post.episode !== undefined) return null;
  return {
    world_id: catalog.world_id, expected_revision: catalog.revision,
    expected_minute: catalog.now, post_id: post.post_id, link: {...film.link},
    minutes: film.minutes, quoted_minor: film.window.price_minor,
  };
}

export function seasonName(chapter) {
  const suffix = ' · ' + chapter.series_id + '/' + chapter.season;
  return Array.from(chapter.series_title).slice(0, 80 - suffix.length).join('').trim() + suffix;
}
