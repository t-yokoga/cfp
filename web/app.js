import {domesticTags} from './shared/domestic-tags.js';
import {filterEditions, localDate, original, remaining} from './shared/time.js';
import {drawGlobe} from './art.js';

const $ = selector => document.querySelector(selector);
const domestic = document.body.hasAttribute('data-domestic');
const dialog = $('dialog');
const detail = $('#detail');
let zoneName = 'JST';
const zones = {JST: 'Asia/Tokyo', AoE: 'Etc/GMT+12'};
const hiddenBadges = {warn: new Set(), ai: new Set()};

function dateInZone(value, zone = zoneName) {
  return localDate(value, zones[zone]);
}
const labels = domestic ? {presentation:'発表申込', manuscript:'原稿提出', registration:'参加登録'}
  : {abstract: '概要締切', paper: '論文締切', notification: '採否通知'};

function deadlineText(item) {
  if (item.precision === 'date') return item.value;
  if (domestic && item.time_assumed) return item.value.slice(0, 10).replaceAll('-', '/') + '（時刻未記載）';
  return dateInZone(item.value) + ' ' + zoneName;
}
const fieldLabels = {...labels, conference_dates: '会期', place: '開催地', venue: '会場',
  city: '開催都市', prefecture: '都道府県', country: '開催国'};
const paths = {
  calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M3 10h18M8 3v4m8-4v4M9 15h6m-3-3v6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  filter: 'M3 6h18M6 12h12M10 18h4',
  down: 'M6 9l6 6 6-6',
  pin: 'M19 10q0 5-7 12Q5 15 5 10a7 7 0 1 1 14 0M14.5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  link: 'M14 4h6v6m0-6L10 14M10 5H5q-1 0-1 1v13q0 1 1 1h13q1 0 1-1v-5',
};

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[name]);
  svg.append(path);
  return svg;
}

function link(url, text) {
  let target;
  try {
    target = new URL(url);
  } catch {
    return el('span', '—');
  }
  if (!['http:', 'https:'].includes(target.protocol)) return el('span', '—');
  const anchor = el('a', text);
  anchor.href = target.href;
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  anchor.append(icon('link'));
  return anchor;
}

function show(title) {
  $('#title').textContent = title;
  detail.replaceChildren();
  dialog.showModal();
  dialog.scrollTop = 0;
}

function nameOf(e) {
  if (domestic && e.occurrence_id && e.conference_dates) return e.acronym + ' ' + e.conference_dates.start;
  return e.acronym + ' ' + e.year + (e.cycle ? (domestic ? ' 第' + e.cycle + '回' : ' · Cycle ' + e.cycle) : '');
}

function periodText(period) {
  if (!period) return '会期未定';
  return period.start + (period.end === period.start ? '' : ' 〜 ' + period.end);
}

function venueDetails(e) {
  const location = el('div', null, 'location');
  const region = (domestic ? [e.city, e.prefecture] : [e.city, e.country]).filter(Boolean);
  if (e.venue) {
    const map = new URL('https://www.google.com/maps/search/');
    map.searchParams.set('api', '1');
    map.searchParams.set('query', [e.venue, ...region].join(', '));
    const anchor = el('a', null, 'venue-map');
    anchor.href = map.href;
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    anchor.setAttribute('aria-label', e.venue + ' を Google マップで開く');
    anchor.append(icon('pin'), el('span', e.venue));
    location.append(anchor);
  }
  if (region.length) location.append(el('span', region.join(domestic ? '，' : ', ')));
  else if (!e.venue && e.place && (!domestic || e.place !== '日本')) location.append(el('span', e.place));
  return location;
}

function showDates(e) {
  show(nameOf(e));
  detail.append(el('p', e.full_name));
  if (e.event_title) detail.append(el('p', e.event_title));
  if (e.urls.home) detail.append(link(e.urls.home, e.urls.home));
  const event = el('section');
  event.append(el('h3', '会期・開催地'), el('strong', periodText(e.conference_dates)), venueDetails(e));
  if (e.meta.sources?.includes('catalog') && !e.urls.home) event.append(el('p', '会期・開催地の参考情報。公式サイトは確認待ちです。'));
  if (e.conference_dates?.source_url) {
    event.append(link(e.conference_dates.source_url, '会期の出典'));
  }
  detail.append(event);
  for (const [key, label] of Object.entries(labels)) {
    const item = e.deadlines[key];
    const section = el('section');
    section.append(el('h3', label));
    if (!item) {
      section.append(el('p','未定'));
    } else {
      section.append(el('strong', deadlineText(item)));
      if (!domestic && item.precision !== 'date') section.append(el('p', original(item)));
      if (item.evidence) section.append(el('blockquote', item.evidence));
      if (item.source === 'override') section.append(el('p','管理者による手動入力'));
      if (item.source_url) section.append(link(item.source_url, item.source_url));
    }
    detail.append(section);
  }
}

function hideBadgeButton(e, kind, label) {
  const button = el('button', label + 'タグを削除', 'dismiss-badge');
  button.onclick = () => {
    hiddenBadges[kind].add(e.id);
    dialog.close();
    render();
    document.getElementById(e.id)?.querySelector('.name')?.focus({preventScroll:true});
  };
  return button;
}

function badges(e) {
  const group = el('div', null, 'badges');
  const warnings = e.meta.validation_warnings.filter(w => w.level === 'warn' && w.code !== 'TZ_ASSUMED');
  if (!hiddenBadges.warn.has(e.id) && warnings.length) {
    const button = el('button','要確認','badge warn');
    button.onclick = () => {
      show(nameOf(e) + ' の確認事項');
      const unique = new Set();
      for (const w of warnings) {
        const key = w.field?.split('.').at(-1);
        const message = (fieldLabels[key] ? fieldLabels[key] + ' · ' : '') + w.message;
        if (!unique.has(message)) detail.append(el('section', message));
        unique.add(message);
      }
      detail.append(el('p','管理画面の「要確認」から該当の開催回を開き、警告の根拠を確認してください。公開値や取得先を修正して警告の原因が解消すると、次の更新で表示が消えます。'));
      detail.append(hideBadgeButton(e, 'warn', '要確認'));
    };
    group.append(button);
  }
  if (!hiddenBadges.ai.has(e.id)) {
    const extracted = Object.entries({...e.deadlines, conference_dates: e.conference_dates})
      .filter(([, item]) => item?.source === 'llm')
      .map(([key]) => fieldLabels[key]);
    if (e.place_source === 'llm') extracted.push(fieldLabels.place);
    if (extracted.length) {
      const button = el('button', 'AI', 'badge ai');
      button.onclick = () => {
        show(nameOf(e) + ' のAI抽出');
        const list = el('ul');
        for (const label of extracted) list.append(el('li', label));
        detail.append(list, hideBadgeButton(e, 'ai', 'AI'));
      };
      group.append(button);
    }
  }
  return group;
}

function row({edition:e, next, closed}, now) {
  const article = el('article', null, 'grid row' + (closed ? ' closed' : ''));
  article.id = e.id;
  const identity = el('div', null, 'identity');
  const name = el('button', nameOf(e), 'name');
  name.title = e.full_name;
  name.onclick = () => showDates(e);
  const tags = el('div', null, 'tags');
  if (!domestic) {
    for (const category of e.categories) tags.append(el('span', category, 'tag'));
  }
  for (const [key, value] of Object.entries(e.rankings)) {
    if (value) tags.append(el('small', key.toUpperCase() + ' ' + value));
  }
  const seriesTags = domestic ? domesticTags.filter(tag => (e.tags || []).includes(tag)) : e.tags || [];
  for (const tag of seriesTags) tags.append(el('span', tag, 'tag custom-tag'));
  identity.append(name, tags);
  if (e.event_title) identity.append(el('small', e.event_title, 'event-title'));
  const due = el('button', null, 'due');
  due.onclick = () => showDates(e);
  due.setAttribute('aria-label', nameOf(e) + ' の締切と根拠');
  const left = el('div', null, 'remaining');
  if (next) {
    due.append(el('span', domestic ? labels[next.key] : next.key, 'type'), el('strong', deadlineText(next.item)));
    let parts = remaining(next.at - now).split(' ');
    if (domestic && next.item.time_assumed && !closed) {
      const today = dateInZone(now).slice(0, 10).replaceAll('/', '-');
      const days = (Date.parse(next.item.value.slice(0, 10)) - Date.parse(today)) / 86400000;
      parts = [days ? days + '日' : '当日'];
    }
    left.append(el('strong', parts[0]), el('small', parts[1]));
    if (!closed && next.at - now < 7 * 86400000) left.classList.add('soon');
  } else {
    due.append(el('span','締切未定'));
    left.textContent = '—';
  }
  const venue = el('div', null, 'venue');
  venue.append(el('strong', periodText(e.conference_dates)), venueDetails(e));
  const secondary = domestic ? ['manuscript', ...($('#registration').checked ? ['registration'] : [])] : ['paper'];
  for (const key of secondary) {
    const item = e.deadlines[key];
    if (item && next?.key !== key) {
      const date = domestic ? deadlineText(item) : dateInZone(item.value).slice(0, 16) + ' ' + zoneName;
      due.append(el('small', (domestic ? labels[key] : key) + ' ' + date));
    }
  }
  const cfp = link(e.urls.cfp, '');
  cfp.className = 'cfp';
  cfp.setAttribute('aria-label', nameOf(e) + (domestic ? ' の開催案内' : ' のCFP'));
  article.append(identity, due, left, venue, badges(e), cfp);
  return article;
}

let editions = [];
let lastRun;
let sort = 'deadline';
function render() {
  const now = Date.now();
  $('#notice').hidden = now - Date.parse(lastRun) < 3 * 86400000;
  $('#notice').textContent = 'データが更新されていない可能性があります';
  const deadlineFields = domestic ? ['presentation', 'manuscript', ...($('#registration').checked ? ['registration'] : [])] : undefined;
  const results = filterEditions(editions, {
    query: $('#query').value, category: $('#category').value,
    closed: $('#closed').checked, ended: $('#ended').checked, sort, deadlineFields
  }, now);
  $('#count').textContent = results.length + '件';
  const rows = $('#rows');
  const focused = document.activeElement;
  const focusedRow = focused.closest('article');
  rows.replaceChildren(...results.map(item => row(item, now)));
  if (!results.length) rows.append(el('p','条件に一致する会議はありません。','empty'));
  if (focusedRow) {
    const row = document.getElementById(focusedRow.id);
    row?.getElementsByClassName(focused.className)[0]?.focus({preventScroll:true});
  }
}

$('#calendar').onclick = () => {
  show('カレンダーを購読');
  const input = el('input');
  input.value = new URL('data/calendar.ics', document.baseURI).href;
  input.readOnly = true;
  input.setAttribute('aria-label','カレンダー購読URL');
  input.onclick = () => input.select();
  const copy = el('button','購読URLをコピー','primary');
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(input.value);
      copy.textContent = 'コピーしました';
    } catch {
      input.select();
      copy.textContent = '選択したURLをコピーしてください';
    }
  };
  detail.append(el('p','カレンダーアプリの「URLで購読」に次のURLを貼り付けてください。'),
                input, copy, el('p','カレンダーアプリへの反映には時間がかかる場合があります。'));
};
$('#close').onclick = () => dialog.close();
document.querySelectorAll('[data-icon]').forEach(node => node.replaceWith(icon(node.dataset.icon)));
if ($('canvas')) drawGlobe($('canvas'));
const sortButtons = document.querySelectorAll('[data-sort]');
for (const button of sortButtons) {
  button.onclick = () => {
    sort = button.dataset.sort === 'deadline' ? 'deadline' : sort === 'start' ? 'start-desc' : 'start';
    for (const option of sortButtons) {
      const active = option.dataset.sort === sort || (sort === 'start-desc' && option.dataset.sort === 'start');
      option.setAttribute('aria-pressed', String(active));
      option.querySelector('span').textContent = active ? (sort === 'start-desc' ? '↓' : '↑') : '';
      if (option.dataset.sort === 'start') {
        const direction = sort === 'start-desc' ? '遅い順' : '早い順';
        option.setAttribute('aria-label', active ? '会期・開催地（開始が' + direction + '）' : '会期・開催地');
      }
    }
    if (lastRun) render();
  };
}
const zoneButtons = document.querySelectorAll('[data-zone]');
for (const button of zoneButtons) {
  button.onclick = () => {
    zoneName = button.dataset.zone;
    for (const option of zoneButtons) option.setAttribute('aria-pressed', String(option === button));
    if (lastRun) render();
  };
}

async function read(path) {
  const response = await fetch(path, {cache:'no-cache'});
  if (!response.ok) throw new Error(path);
  return response.json();
}

async function load() {
  try {
    const [data, status, enums] = await Promise.all([
      read('data/conferences.json'), read('data/status.json'), read(new URL('./shared/enums.json', import.meta.url))
    ]);
    editions = data.editions;
    lastRun = status.last_run;
    $('#updated').textContent = lastRun ? '最終更新　' + dateInZone(lastRun, 'JST').slice(0,16) + ' JST' : '';
    const previewLabel = data.preview_label || (data.demo ? '表示確認用データ' : '');
    if (domestic && previewLabel) $('#updated').append(el('span', ' · ' + previewLabel));
    for (const category of enums.categories) $('#category').add(new Option(category, category));
    $('.filters').addEventListener('input', render);
    render();
    setInterval(render, 60000);
  } catch {
    const retry = el('button','再読み込み','primary');
    retry.onclick = () => location.reload();
    $('#rows').replaceChildren(el('p','会議データを読み込めませんでした。','empty'), retry);
  }
}
load();
