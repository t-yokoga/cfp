import {filterEditions, localDate, original, remaining} from './shared/time.js';
import {drawGlobe} from './art.js';

const $ = selector => document.querySelector(selector);
const dialog = $('dialog');
const detail = $('#detail');
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
const zoneName = zone === 'Asia/Tokyo' ? 'JST' : zone;
const labels = {abstract: '概要締切', paper: '論文締切', notification: '採否通知'};
const paths = {
  calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M3 10h18M8 3v4m8-4v4M9 15h6m-3-3v6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  filter: 'M3 6h18M6 12h12M10 18h4',
  down: 'M6 9l6 6 6-6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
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
  return e.acronym + ' ' + e.year + (e.cycle ? ' · Cycle ' + e.cycle : '');
}

function periodText(period) {
  if (!period) return '会期未定';
  return period.start + (period.end === period.start ? '' : ' 〜 ' + period.end);
}

function venueDetails(e) {
  const list = el('dl', null, 'location');
  for (const [key, label] of [['venue', '会場'], ['city', '開催都市'], ['country', '開催国']]) {
    list.append(el('dt', label), el('dd', e[key] || '—'));
  }
  if (e.place && ![e.venue, e.city, e.country, [e.city, e.country].filter(Boolean).join(', '),
    [e.venue, e.city, e.country].filter(Boolean).join(', ')].includes(e.place)) {
    list.append(el('dt', '開催地'), el('dd', e.place));
  }
  return list;
}

function showDates(e) {
  show(nameOf(e));
  detail.append(el('p', e.full_name));
  const event = el('section');
  event.append(el('h3', '会期・開催地'), el('strong', periodText(e.conference_dates)), venueDetails(e));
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
      const dateOnly = key === 'notification';
      section.append(el('strong', dateOnly ? item.value : localDate(item.value) + ' ' + zoneName));
      if (!dateOnly) section.append(el('p', original(item)));
      if (item.time_assumed) section.append(el('p','時刻の記載がないため 23:59:59 を補完'));
      if (item.tz_assumed) section.append(el('p','タイムゾーンの記載がないため AoE を使用'));
      if (item.evidence) section.append(el('blockquote', item.evidence));
      if (item.source === 'override') section.append(el('p','管理者による手動入力'));
      if (item.source_url) section.append(link(item.source_url, item.source_url));
    }
    detail.append(section);
  }
}

function badges(e) {
  const group = el('div', null, 'badges');
  const deadlines = Object.values(e.deadlines);
  const warnings = e.meta.validation_warnings.filter(w => w.level === 'warn');
  if (warnings.length) {
    const button = el('button','要確認','badge warn');
    button.onclick = () => {
      show(nameOf(e) + ' の確認事項');
      const unique = new Set();
      for (const w of warnings) {
        const key = w.field?.split('.').at(-1);
        const message = (labels[key] ? labels[key] + ' · ' : '') + w.message;
        if (!unique.has(message)) detail.append(el('section', message));
        unique.add(message);
      }
      detail.append(el('p','管理画面の「要確認」から該当の開催回を開き、警告の根拠を確認してください。日付・タイムゾーンなどを修正して警告の原因が解消すると、次の更新で表示が消えます。'));
    };
    group.append(button);
  }
  if (!e.meta.monitoring) group.append(el('span','監視停止','badge'));
  if (e.deadline_history.some(h => h.kind === 'extension')) group.append(el('span','Extended','badge extended'));
  if (!e.meta.confirmed) {
    const button = el('button','未確認','badge status-help');
    button.onclick = () => {
      show(nameOf(e) + ' の確認方法');
      detail.append(el('p','管理画面の「開催回」で公開中の締切と会期を確認し、「この開催回を確認済みにする」を押してください。次の更新で反映されます。公開中の締切や会期が変わると再確認が必要です。'));
    };
    group.append(button);
  }
  if (deadlines.some(d => d?.source === 'llm')) group.append(el('span','AI抽出','badge ai'));
  if (deadlines.some(d => d?.time_assumed)) group.append(el('span','時刻補完','badge'));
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
  for (const category of e.categories) tags.append(el('span', category, 'tag'));
  for (const [key, value] of Object.entries(e.rankings)) {
    if (value) tags.append(el('small', key.toUpperCase() + ' ' + value));
  }
  for (const tag of e.tags || []) tags.append(el('span', tag, 'tag custom-tag'));
  identity.append(name, el('small', e.full_name, 'full-name'), tags);
  const due = el('button', null, 'due');
  due.onclick = () => showDates(e);
  due.setAttribute('aria-label', nameOf(e) + ' の締切と根拠');
  const left = el('div', null, 'remaining');
  if (next) {
    due.append(el('span', labels[next.key], 'type'), el('strong', localDate(next.at) + ' ' + zoneName),
               el('small', original(next.item)));
    const parts = remaining(next.at - now).split(' ');
    left.append(el('strong', parts[0]), el('small', parts[1]));
    if (!closed && next.at - now < 7 * 86400000) left.classList.add('soon');
  } else {
    due.append(el('span','締切未定'));
    left.textContent = '—';
  }
  const venue = el('div', null, 'venue');
  venue.append(el('strong', periodText(e.conference_dates)), venueDetails(e));
  if (next?.key !== 'paper' && e.deadlines.paper) {
    due.append(el('small', '論文締切 ' + localDate(e.deadlines.paper.value).slice(0, 16) + ' ' + zoneName));
  }
  const cfp = link(e.urls.cfp, '');
  cfp.className = 'cfp';
  cfp.setAttribute('aria-label', nameOf(e) + ' のCFP');
  article.append(identity, due, left, venue, badges(e), cfp);
  return article;
}

let editions = [];
let lastRun;
function render() {
  const now = Date.now();
  $('#notice').hidden = now - Date.parse(lastRun) < 3 * 86400000;
  $('#notice').textContent = 'データが更新されていない可能性があります';
  const results = filterEditions(editions, {
    query: $('#query').value, category: $('#category').value,
    paused: $('#paused').checked, closed: $('#closed').checked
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
drawGlobe($('canvas'));
$('#zone').textContent = '端末時刻 ' + zoneName + ' / 元の表記';

async function read(path) {
  const response = await fetch(path, {cache:'no-cache'});
  if (!response.ok) throw new Error(path);
  return response.json();
}

async function load() {
  try {
    const [data, status, enums] = await Promise.all([
      read('data/conferences.json'), read('data/status.json'), read('shared/enums.json')
    ]);
    editions = data.editions;
    lastRun = status.last_run;
    $('#updated').textContent = '最終更新　' + localDate(lastRun).slice(0,16) + ' ' + zoneName;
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
