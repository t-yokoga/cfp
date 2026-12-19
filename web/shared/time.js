const pad = number => String(number).padStart(2, '0');

export function localDate(value, timeZone) {
  const d = new Date(value);
  if (timeZone) {
    return new Intl.DateTimeFormat('sv-SE', {timeZone, dateStyle:'short', timeStyle:'medium', hourCycle:'h23'})
      .format(d).replaceAll('-', '/');
  }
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

export function nextDeadline(edition, now, fields = ['abstract', 'paper']) {
  const dates = fields.filter(key => edition.deadlines[key]).map(key => ({
    key, item: edition.deadlines[key], at: Date.parse(edition.deadlines[key].value)
  })).sort((a, b) => a.at - b.at);
  return dates.find(date => date.at > now) ?? dates.at(-1) ?? null;
}

export function filterEditions(editions, filters, now) {
  const query = filters.query.trim().toLowerCase();
  const today = localDate(now, 'Asia/Tokyo').slice(0, 10).replaceAll('/', '-');
  const results = [];
  for (const edition of editions) {
    if (!filters.paused && !edition.meta.monitoring) continue;
    if (filters.category && !edition.categories.includes(filters.category)) continue;
    if (query && ![edition.acronym, edition.full_name, edition.venue, edition.city, edition.prefecture, edition.country,
      edition.place, ...(edition.tags || [])].some(value => value?.toLowerCase().includes(query))) continue;
    const next = nextDeadline(edition, now, filters.deadlineFields);
    const closed = next !== null && next.at <= now;
    const end = edition.conference_dates?.end;
    const ended = end && end < today;
    if (ended ? !filters.ended : closed && !filters.closed) continue;
    results.push({edition, next, closed});
  }
  if (filters.sort === 'start' || filters.sort === 'start-desc') {
    const direction = filters.sort === 'start' ? 1 : -1;
    return results.sort((a, b) => {
      const first = a.edition.conference_dates?.start;
      const second = b.edition.conference_dates?.start;
      if (!first || !second) return Number(Boolean(second)) - Number(Boolean(first));
      return first.localeCompare(second) * direction;
    });
  }
  // Upcoming first, then unannounced, then most recently closed.
  return results.sort((a, b) => {
    if (a.closed !== b.closed) return a.closed ? 1 : -1;
    if (!a.next && !b.next) return a.edition.acronym.localeCompare(b.edition.acronym) || a.edition.year - b.edition.year;
    if (!a.next || !b.next) return a.next ? -1 : 1;
    return (a.next.at - b.next.at) * (a.closed ? -1 : 1);
  });
}

export function previewInstant(input, zones) {
  const label = input.tz_label || 'AoE';
  const zone = zones.find(z => z.label === label);
  let clock = input.time || '23:59';
  if (!/^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$/.test(clock)) throw Error('時刻は HH:MM で入力してください');
  clock = ['23:59','24:00'].includes(clock) ? '23:59:59' : clock + ':00';
  const wall = Date.parse(input.date + 'T' + clock + 'Z');
  if (!Number.isFinite(wall)) throw Error('日付を入力してください');
  if (zone?.iana) {
    const fmt = new Intl.DateTimeFormat('sv-SE', {timeZone:zone.iana, dateStyle:'short', timeStyle:'medium',hourCycle:'h23'});
    const offsetAt = ms => Date.parse(fmt.format(ms).replace(' ', 'T') + 'Z') - ms;
    const offsets = new Set([offsetAt(wall-86400000),offsetAt(wall+86400000)]);
    const times = [...offsets].map(offset => wall-offset).filter(ms => ms + offsetAt(ms) === wall);
    if (times.length !== 1) throw Error('夏時間の切り替えで時刻を確定できません');
    return times[0];
  }
  const match = /^(?:UTC|GMT)?([+-])(\d{1,2})(?::([0-5]\d))?$/.exec(zone?.offset || label);
  if (!match || +match[2] > 23) throw Error('タイムゾーンを確認してください');
  return wall - (match[1] === '+' ? 1 : -1) * (+match[2]*60 + Number(match[3] || 0))*60000;
}

export function preview(input, zones) {
  const ms = previewInstant(input,zones);
  const at = hours => new Date(ms + hours*3600000).toISOString().slice(0,19).replace('T',' ');
  return at(9) + ' JST  /  ' + at(-12) + ' AoE';
}
