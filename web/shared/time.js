const pad = number => String(number).padStart(2, '0');

export function localDate(value) {
  const d = new Date(value);
  return [d.getFullYear(), pad(d.getMonth() + 1), pad(d.getDate())].join('/') +
    ' ' + [pad(d.getHours()), pad(d.getMinutes()), pad(d.getSeconds())].join(':');
}

export function original(item) {
  return item.value.slice(0, 19).replace('T', ' ').replaceAll('-', '/') + ' ' + item.tz_label;
}

export function remaining(ms) {
  if (ms <= 0) return '締切済み';
  const minutes = Math.ceil(ms / 60000);
  if (minutes < 60) return minutes + '分';
  if (minutes < 1440) return Math.floor(minutes / 60) + '時間 ' + minutes % 60 + '分';
  return Math.floor(minutes / 1440) + '日 ' + Math.floor(minutes / 60) % 24 + '時間';
}

export function nextDeadline(edition, now) {
  const dates = ['abstract', 'paper'].filter(key => edition.deadlines[key]).map(key => ({
    key, item: edition.deadlines[key], at: Date.parse(edition.deadlines[key].value)
  })).sort((a, b) => a.at - b.at);
  return dates.find(date => date.at > now) ?? dates.at(-1) ?? null;
}

export function filterEditions(editions, filters, now) {
  const query = filters.query.trim().toLowerCase();
  const results = [];
  for (const edition of editions) {
    if (!filters.paused && !edition.meta.monitoring) continue;
    if (filters.category && !edition.categories.includes(filters.category)) continue;
    if (!([edition.acronym, edition.full_name].some(name => name.toLowerCase().includes(query)))) continue;
    const next = nextDeadline(edition, now);
    const closed = next !== null && next.at <= now;
    if (closed && !filters.closed) continue;
    results.push({edition, next, closed});
  }
  // Upcoming first, then unannounced, then most recently closed.
  return results.sort((a, b) => {
    if (a.closed !== b.closed) return a.closed ? 1 : -1;
    if (!a.next && !b.next) return a.edition.acronym.localeCompare(b.edition.acronym) || a.edition.year - b.edition.year;
    if (!a.next || !b.next) return a.next ? -1 : 1;
    return (a.next.at - b.next.at) * (a.closed ? -1 : 1);
  });
}
