import {main,el,box,panel,input,label,button,link,select,safe,nowYear} from './ui.js';
import {isConfFinder,registration} from './register-series.js';

function addSeries(app, back) {
  const acronym = input();
  const url = input('', 'url');
  url.placeholder = 'https://';
  const save = button('登録', async () => {
    const item = {...registration(acronym.value, url.value, nowYear),
      updated_at:new Date().toISOString(), updated_by:app.user};
    await app.save('watchlist.json', item.series_id, data => {
      if (data.series.some(series => series.series_id === item.series_id)) {
        throw Error('この略称のシリーズが登録済みです');
      }
      data.series.push(item);
    }, back);
  }, 'primary');
  main.replaceChildren(box(button('← シリーズ', back), el('h2', 'シリーズを追加')),
    panel(null, label('略称', acronym), label('公式サイトまたはConfFinderのURL（任意）', url),
      el('p', '公式サイトが未定なら、ConfFinderの会議詳細URLを入力するか、空欄でCCFDDLを追跡できます。URLから開催年を読み取れない場合は今年の開催回として登録します。', 'hint')),
    box(save));
  acronym.focus();
}

export function editSeries(app, old, focusYear) {
  const back = () => app.navigate(1);
  if (!old && app.user) {
    addSeries(app, back);
    return;
  }
  const s = old;
  main.replaceChildren(box(button('← シリーズ',back),el('h2',s.acronym)));
  const acronym = input(s.acronym), id = input(s.series_id), full = input(s.full_name);
  id.disabled = true;
  const active = input(s.active ?? true,'checkbox');
  const autoMetadata = input(s.auto_metadata,'checkbox');
  const published = app.editions.filter(e=>e.series_id===s.series_id).at(-1);
  const categories = app.enums.categories.map(c => input(s.categories?.includes(c),'checkbox'));
  const tagInput = input(s.tags?.join(', '));
  const ranks = ['','A*','A','B','C'];
  const icore = select(ranks,s.rankings?.icore), ccf = select(ranks,s.rankings?.ccf);
  const platform = select(app.enums.platforms,s.platform || 'generic');
  const pattern = input(s.url_pattern), preview = box();
  const paths = el('textarea');
  paths.value = (s.page_candidates || ['', 'cfp/', 'dates/']).join('\n');
  const track = input(s.track_hint), cycles = input(s.cycle_hints?.join(', '));
  const note = el('textarea',s.note);
  const urls = el('div');
  function addUrl(year='', url='') {
    const y = input(year,'number'), address = input(url,'url');
    y.placeholder = '開催年';
    address.placeholder = 'https://';
    const row = box(label('年',y),label('URL',address));
    if (app.user) row.append(button('行を削除',()=>row.remove()));
    urls.append(row);
    return address;
  }
  for (const [year,list] of Object.entries(s.urls_by_year || {})) {
    for (const url of list) addUrl(year,url);
  }
  function expand(year) {
    return pattern.value.trim().replaceAll('{year}',String(year)).replaceAll('{yy}',String(year).slice(-2));
  }
  pattern.oninput = () => {
    preview.replaceChildren(...[nowYear,nowYear+1].map(year=>link(expand(year))));
  };
  pattern.oninput();
  const trackCatalogs = input(s.track_catalogs,'checkbox');
  const listings = el('div');
  function addListing(year='', url='') {
    const y = input(year,'number'), address = input(url,'url');
    const row = box(label('開催年',y),label('ConfFinder会議詳細URL',address));
    if (app.user) row.append(button('行を削除',()=>row.remove()));
    listings.append(row);
    return address;
  }
  for (const [year,url] of Object.entries(s.conffinder_by_year || {})) addListing(year,url);
  const tracking = panel('公式サイトが未定の会議',
    label('CCFDDLで略称と開催年を追跡する',trackCatalogs),listings);
  if (app.user) tracking.append(button('＋ ConfFinderのURLを追加',()=>addListing().focus()));
  const byYear = panel('年ごとのURL',urls);
  if (app.user) byYear.append(button('＋ URLを追加',()=>addUrl().focus()));
  main.append(panel('基本情報',box(label('略称',acronym),label('シリーズID',id),label('監視する',active)),
    label('正式名',full),label('タグ（カンマ区切り）',tagInput),box(...categories.map((c,i)=>label(app.enums.categories[i],c))),
    label('公式ページから正式名・分野・タグを補完する',autoMetadata),
    ...(s.auto_metadata && published ? [el('p', '公開中　' + [published.full_name,
      ...published.categories, ...(published.tags || [])].join(' · '), 'hint')] : []),
    box(label('ICORE',icore),label('CCF',ccf),label('プラットフォーム',platform))),
    panel('取得先',label('URLパターン（{year} または {yy}）',pattern),preview,
      label('試すパス（1行に1件、空行はトップページ）',paths)),byYear,tracking,
    panel('抽出条件',label('トラックの手がかり',track),label('サイクルの手がかり（カンマ区切り）',cycles),label('メモ',note)));
  if (!app.user) {
    main.querySelectorAll('input,textarea,select').forEach(n=>n.disabled=true);
    if (focusYear) byYear.scrollIntoView();
    return;
  }
  if (focusYear) addUrl(focusYear).focus();
  const actions = box();
  actions.append(button('シリーズを削除',async()=>{
    if (!confirm(s.acronym + ' を削除すると、すべての開催回が公開対象から外れます。削除しますか？')) return;
    await app.save('watchlist.json','削除 ' + s.series_id, data=>{
      const current = data.series.find(x=>x.series_id===s.series_id);
      if (current?.updated_at !== s.updated_at) throw Error('シリーズが更新されています。再読み込みしてください');
      data.series = data.series.filter(x=>x.series_id!==s.series_id);
    },back);
  },'danger'));
  actions.append(button('保存',async()=>{
    const selected = app.enums.categories.filter((_,i)=>categories[i].checked);
    if (!/^[a-z0-9-]+$/.test(id.value) || !full.value.trim() || !acronym.value.trim() || !selected.length)
      throw Error('略称・正式名・シリーズID（小文字英数字とハイフン）・分野を入力してください');
    if (pattern.value.trim() && (!/\{(?:year|yy)\}/.test(pattern.value) || /[{}]/.test(expand(nowYear)) || !safe(expand(nowYear))))
      throw Error('URLパターンには http(s) と {year} または {yy} が必要です');
    const years = {};
    for (const row of urls.children) {
      const [y,url] = row.querySelectorAll('input');
      if (!y.value && !url.value) continue;
      if (!/^\d{4}$/.test(y.value) || !safe(url.value)) throw Error('年別URLには4桁の年と http(s) URL が必要です');
      (years[y.value] ??= []).push(url.value.trim());
    }
    const confFinderByYear = {};
    for (const row of listings.children) {
      const [y,url] = row.querySelectorAll('input');
      if (!y.value && !url.value) continue;
      if (!/^\d{4}$/.test(y.value) || !safe(url.value) || !isConfFinder(new URL(url.value))) {
        throw Error('開催年とConfFinderの会議詳細URLを入力してください');
      }
      if (confFinderByYear[y.value]) throw Error('ConfFinderのURLは開催年ごとに1件登録できます');
      confFinderByYear[y.value] = url.value.trim();
    }
    const tags = [...new Set(tagInput.value.split(/[,、]/).map(v=>v.trim().normalize()).filter(Boolean))];
    if (tags.some(tag=>Array.from(tag).length>40)) throw Error('タグは1件40文字以内で入力してください');
    const hints = cycles.value.split(',').map(v=>v.trim()).filter(Boolean);
    const item = {...s,series_id:id.value,acronym:acronym.value.trim(),full_name:full.value.trim(),
      categories:selected,tags,active:active.checked,auto_metadata:autoMetadata.checked,rankings:{icore:icore.value||null,ccf:ccf.value||null},
      platform:platform.value,url_pattern:pattern.value.trim()||null,page_candidates:paths.value.split('\n').map(v=>v.trim()),
      urls_by_year:years,track_catalogs:trackCatalogs.checked,conffinder_by_year:confFinderByYear,track_hint:track.value.trim()||null,cycle_hints:hints.length?hints:null,
      note:note.value||null,updated_at:new Date().toISOString(),updated_by:app.user};
    await app.save('watchlist.json',item.series_id,data=>{
      const index = data.series.findIndex(x=>x.series_id===item.series_id);
      if (data.series[index]?.updated_at !== s.updated_at) throw Error('ほかの編集が反映されています。再読み込みしてください');
      data.series[index] = item;
    },back);
  },'primary'));
  main.append(actions);
}
