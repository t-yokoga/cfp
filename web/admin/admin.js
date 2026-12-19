import {GitHub} from './github.js';
import {editSeries} from './series.js';
import {editEdition} from './edition.js';
import {diff} from '../shared/diff.js';
import {localDate} from '../shared/time.js';
import {main,el,box,panel,input,label,button,link,evidence,notice} from './ui.js';

const account = document.querySelector('#account');
const tabs = [...document.querySelectorAll('nav button')];
const host = location.hostname;
const domestic = document.body.hasAttribute('data-domestic');
const preview = domestic && ['localhost','127.0.0.1','[::1]'].includes(host);
const cachePath = domestic ? 'cache/domestic/' : 'cache/';
const defaults = host.endsWith('.github.io') ? [host.split('.')[0],location.pathname.split('/')[1]] : ['t-yokoga','cfp'];
const storageKey = 'cfp:' + location.pathname + ':auth';
const app = {navigate,save,state,domestic,editions:[],watch:{series:[]},overrides:{editions:{}}};
let api, status, cache, busy = false;
let [owner,repo] = defaults;
const groups = {
  conflicts:'日付・トラックの確認',warnings:'警告',unconfirmed:'締切間近・未確認',
  page_changed:'ページの変更',url_needed:'URL登録待ち',fetch_failing:'取得失敗',
  fetch_transient:'一時的な取得エラー',errors:'実行エラー'
};

async function state() {
  if (!cache) cache = preview ? {auto_values:{}} : JSON.parse((await api.read(cachePath + 'state.json')).text);
  return cache;
}

async function save(file,summary,change,done) {
  if (busy || !app.user) return;
  busy = true;
  main.inert = true;
  document.querySelector('header').inert = true;
  try {
    const data = await api.save(file,summary,change);
    if (file==='watchlist.json') app.watch = data;
    else app.overrides = data;
    cache = null;
    done();
    notice(file === 'watchlist.json'
      ? '保存しました。次回の定期収集、または「収集を手動実行」で反映されます。'
      : '保存しました。数分後に反映されます。');
  } finally {
    busy = false;
    main.inert = false;
    document.querySelector('header').inert = false;
  }
}

function navigate(index) {
  if (!status && index!==3) return;
  notice('');
  tabs.forEach((tab,i)=>tab.setAttribute('aria-current',String(i===index)));
  main.replaceChildren();
  [queue,()=>list(false),()=>list(true),settings][index]();
  window.scrollTo(0,0);
}
tabs.forEach((tab,i)=>tab.onclick=()=>navigate(i));
account.onclick = ()=>navigate(3);

function openSeries(s,year) {
  navigate(1);
  editSeries(app,s,year);
}
function openEdition(s,id) {
  navigate(2);
  editEdition(app,s,app.editions.find(e=>e.id===id),id);
}

function list(editions) {
  const title = box(el('h2',editions?'開催回':'シリーズ'),el('span',app.watch.series.length+'シリーズ'));
  if (!editions) {
    if (app.user) title.append(button('＋ シリーズを追加',()=>openSeries(null),'primary'));
    const workflow = 'https://github.com/' + owner + '/' + repo + '/actions/workflows/update.yml';
    title.append(link(workflow,domestic ? '国内の収集を手動実行（GitHub Actions）' : '収集を手動実行（GitHub Actions）'));
  }
  const search = input('','search');
  search.placeholder = '略称・正式名を検索';
  search.setAttribute('aria-label',search.placeholder);
  const results = el('div');
  main.append(title,search,results);
  search.oninput = ()=>{
    results.replaceChildren();
    for (const s of [...app.watch.series].sort((a,b)=>a.acronym.localeCompare(b.acronym))) {
      const published = s.auto_metadata && app.editions.filter(e=>e.series_id===s.series_id).at(-1);
      const fullName = s.full_name === s.acronym ? published?.full_name ?? s.full_name : s.full_name;
      const categories = s.categories.length === 1 && s.categories[0] === 'OTHER'
        ? published?.categories ?? s.categories : s.categories;
      if (!(s.acronym+' '+fullName).toLowerCase().includes(search.value.trim().toLowerCase())) continue;
      const title = box(el('b',s.acronym),el('small',categories.join(' · ')));
      if (!s.active) title.append(el('span','監視停止','badge'));
      const actions = box();
      if (editions) {
        const ids = new Set(app.editions.filter(e=>e.series_id===s.series_id).map(e=>e.id));
        for (const [id,edit] of Object.entries(app.overrides.editions)) {
          if (edit.series_id===s.series_id && edit.create) ids.add(id);
        }
        for (const id of [...ids].sort()) {
          const entry = app.editions.find(e=>e.id===id);
          const date = entry?.conference_dates?.start;
          actions.append(button((entry?.occurrence_id ? (date || entry.event_title || entry.year)
            : id.slice(s.series_id.length+1))+(entry?.meta.confirmed?' ✓':''),()=>openEdition(s,id)));
        }
        if (app.user) actions.append(button('＋ 開催回を追加',()=>openEdition(s)));
        if (!actions.children.length) actions.append(el('small','開催回なし'));
      } else actions.append(button(app.user?'編集':'詳細',()=>openSeries(s)));
      results.append(box(panel(null,title,el('small',fullName)),actions));
    }
    if (!results.children.length) results.append(el('p','該当するシリーズはありません'));
  };
  results.className = 'results';
  search.oninput();
}

async function changes(q,detail) {
  if (!/^[a-f0-9]{12}$/.test(q.key)) throw Error('差分の識別子が不正です');
  const files = await Promise.all(['.prev.txt','.txt'].map(s=>api.read(cachePath + 'pages/'+q.key+s)));
  const lines = diff(files[0].text,files[1].text);
  detail.replaceChildren(...lines.map(([kind,text])=>el('div',(kind==='add'?'+ ':'− ')+text,kind)));
  if (!lines.length) detail.textContent='変更なし';
}

async function conflicts(q,detail) {
  const data = await state();
  const cards = [];
  for (const [key,entry] of Object.entries(data.extractions)) {
    if (entry.edition_id!==q.edition_id) continue;
    const url = key.split('|')[0];
    if (data.pages[url]?.content_hash!==entry.content_hash) continue;
    const [fields,issues] = entry.result;
    const conflictFields = app.editions.find(e=>e.id===q.edition_id)?.meta.validation_warnings
      .filter(w=>w.code==='CONFLICTING_PAGES').map(w=>w.field) || [];
    for (const [field,item] of Object.entries(fields)) {
      if (conflictFields.includes(field)) cards.push(panel(field,evidence(item)));
    }
    if (issues.length) {
      const page = data.pages[url];
      const source = link(page.final_url || url,'原文を確認 ↗');
      const content = el('div');
      const show = button('日程の抜粋',async()=>{
        const file = await api.read(cachePath + 'pages/'+page.key+'.txt');
        content.replaceChildren(el('pre',file.text));
      });
      cards.push(panel([...new Set(issues.map(issue=>issue[1]))].join(' · '),source,box(show),content));
    }
  }
  detail.className = 'compare';
  detail.replaceChildren(...cards);
  if (!cards.length) detail.textContent = '候補の記録がありません。開催回の出典を確認してください。';
}

function queue() {
  const items = [...status.review_queue,...status.errors.map(e=>({...e,kind:'errors',reason:e.message}))];
  const unique = new Map(items.map(q=>[JSON.stringify(q),q]));
  main.append(box(el('h2','要確認'),el('span',unique.size+'件（重複を除く）')));
  for (const [kind,title] of Object.entries(groups)) {
    const entries = [...unique.values()].filter(q=>q.kind===kind);
    if (!entries.length) continue;
    const group = el('details');
    group.open = !main.querySelector('details');
    group.append(el('summary',title+'　'+entries.length+'件'));
    for (const q of entries) {
      const s = app.watch.series.find(s=>s.series_id===q.series_id);
      const info = box(el('b',(s?.acronym || q.series_id || '')+' '+(q.year || '')),el('span',q.reason || q.stage));
      const detail = el('div');
      const actions = box();
      if (q.url) info.append(link(q.url,'出典 ↗'));
      if (kind==='page_changed') actions.append(button('差分',()=>changes(q,detail)));
      if (kind==='conflicts') actions.append(button('候補と根拠',()=>conflicts(q,detail)));
      if (s && kind==='url_needed') actions.append(button('URLを確認',()=>openSeries(s,q.year)));
      else if (s) {
        const ids = q.edition_id ? [q.edition_id] : app.editions.filter(e=>e.year===q.year && e.series_id===s.series_id).map(e=>e.id);
        for (const id of ids) actions.append(button(ids.length>1?id:'開催回 →',()=>openEdition(s,id)));
      }
      group.append(panel(null,box(info,actions),detail));
    }
    main.append(group);
  }
  if (!items.length) main.append(panel('確認が必要な項目はありません'));
}

function clearLogin() {
  localStorage.removeItem(storageKey);
  sessionStorage.removeItem(storageKey);
}
function settings() {
  if (preview) {
    main.append(el('h2','設定'), el('p','ローカルプレビューは閲覧専用です。'));
    return;
  }
  const user = input(owner), project = input(repo), token = input('','password');
  token.autocomplete = 'off';
  const remember = input(false,'checkbox');
  const controls = box();
  if (localStorage.getItem(storageKey) || sessionStorage.getItem(storageKey)) controls.append(button('ログアウト',()=>{
    clearLogin();
    location.reload();
  },'danger'));
  controls.append(button('接続を確認してログイン',async()=>{
    if (!token.value.trim()) throw Error('トークンを入力してください');
    const credentials = {owner:user.value.trim(),repo:project.value.trim(),token:token.value.trim()};
    const target = new GitHub(credentials.owner,credentials.repo,credentials.token,domestic);
    await target.verify();
    clearLogin();
    (remember.checked ? localStorage : sessionStorage).setItem(storageKey,JSON.stringify(credentials));
    token.value = '';
    location.reload();
  },'primary'));
  main.append(el('h2','設定'),panel('GitHub 接続',box(label('所有者',user),label('リポジトリ',project)),
    el('p','公開データは現在の Pages から読み込みます。編集対象のリポジトリを確認してください。'),
    link('https://github.com/settings/personal-access-tokens/new','Fine-grained token を作成 ↗'),
    el('p','有効期限を設定（例：90日）し、Only select repositories で対象を1件だけ選び、Contents を Read and write に設定してください。'),
    el('p',owner+'.github.io 配下の Pages はブラウザの保存領域を共有します。権限は対象リポジトリだけに絞ってください。','hint'),
    label('Personal access token',token), label('この端末に記憶する',remember),controls));
}

async function read(path) {
  const response = await fetch(typeof path === 'string' ? '../'+path : path, {cache:'no-store'});
  if (!response.ok) throw Error('公開データを取得できません');
  return response.json();
}
async function start() {
  const stored = sessionStorage.getItem(storageKey) || localStorage.getItem(storageKey);
  let message = '';
  if (stored && !preview) {
    try {
      const credentials = JSON.parse(stored);
      api = new GitHub(credentials.owner,credentials.repo,credentials.token,domestic);
      app.user = await api.verify();
      owner = credentials.owner;
      repo = credentials.repo;
      account.textContent = app.user + ' · ' + owner + '/' + repo;
    } catch {
      clearLogin();
      message = 'ログインを確認できません。設定から再接続してください。';
    }
  }
  if (!app.user) api = new GitHub(owner,repo,'',domestic);
  const [published,report,enums] = await Promise.all([read('data/conferences.json'), read('data/status.json'), read(new URL('../shared/enums.json', import.meta.url))]);
  const files = ['data/watchlist.json','data/overrides.json'];
  let data;
  try {
    data = preview ? await Promise.all(files.map(read)) : await Promise.all(files.map(async path =>
      JSON.parse((await api.read(api.dataPath + path.split('/').at(-1))).text)));
  } catch {
    app.user = null;
    account.textContent = '閲覧のみ';
    message = 'GitHub の最新版を取得できないため、公開中のデータを表示しています。';
    data = await Promise.all(files.map(read));
  }
  [app.watch,app.overrides] = data;
  app.editions = published.editions;
  app.enums = enums;
  status = report;
  document.querySelector('#stamp').textContent = '公開データ生成　'+localDate(published.generated_at)+' · '+Intl.DateTimeFormat().resolvedOptions().timeZone;
  navigate(0);
  if (message) notice(message,true);
}
start().catch(()=>main.replaceChildren(el('p','データを読み込めませんでした。'),button('再読み込み',()=>location.reload())));
