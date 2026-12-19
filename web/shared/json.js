function compare(a, b) {
  const left = Array.from(a), right = Array.from(b);
  for (let i = 0; i < Math.min(left.length, right.length); i++) {
    const delta = left[i].codePointAt(0) - right[i].codePointAt(0);
    if (delta) return delta;
  }
  return left.length - right.length;
}

// Serialize directly so integer-like keys also follow Python string ordering.
function encode(value, pretty, depth = 0) {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(!pretty && typeof value === 'string' ? value.normalize() : value);
  }
  const array = Array.isArray(value);
  const [open, close] = array ? '[]' : '{}';
  const keys = Object.keys(value);
  if (!array) keys.sort(compare);
  if (!keys.length) return open + close;
  const indent = pretty ? '\n' + '  '.repeat(depth) : '';
  const next = pretty ? indent + '  ' : '';
  const entries = keys.map(key => {
    const label = array ? '' : JSON.stringify(pretty ? key : key.normalize()) + (pretty ? ': ' : ':');
    return label + encode(value[key], pretty, depth + 1);
  });
  return open + next + entries.join(',' + next) + indent + close;
}

export const stableJson = value => encode(value, true) + '\n';
export const canonicalJson = value => encode(value, false);

export async function hash(value) {
  const bytes = new TextEncoder().encode(canonicalJson(value));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join('');
}

export function snapshot(edition) {
  const deadlines = {};
  const keys = ['abstract', 'paper', 'notification', ...['presentation', 'manuscript', 'registration']
    .filter(key => key in edition.deadlines)];
  for (const key of keys) {
    const item = edition.deadlines[key];
    if (!item) deadlines[key] = null;
    else if (key === 'notification') deadlines[key] = {date:item.value, precision:'date'};
    else deadlines[key] = {
      utc:new Date(item.value).toISOString().slice(0,19) + 'Z', precision:'datetime',
      time_assumed:item.time_assumed, tz_assumed:item.tz_assumed
    };
  }
  const period = edition.conference_dates;
  return {deadlines, conference_dates:period ? {start:period.start, end:period.end} : null};
}
