import {preview,previewInstant} from '../shared/time.js';
import {snapshot,hash,canonicalJson} from '../shared/json.js';
import {automatic} from './github.js';
import {main,el,box,panel,input,label,button,select,safe,display,evidence,nowYear} from './ui.js';

const internationalDeadlines = {
  'deadlines.abstract':'概要締切','deadlines.paper':'論文締切','deadlines.notification':'採否通知'
};
const domesticDeadlines = {
  'deadlines.presentation':'発表申込','deadlines.manuscript':'原稿提出','deadlines.registration':'参加登録'
};
const eventFields = {
  conference_dates:'会期',venue:'会場',city:'開催都市',prefecture:'都道府県',country:'開催国',place:'開催地（自由記述）','urls.cfp':'CFP URL','urls.home':'公式サイト'
};
const timed = key => key.startsWith('deadlines.') && key !== 'deadlines.notification';
const published = (entry,key) => key.split('.').reduce((obj,k)=>obj?.[k],entry);

function editor(key, title, existing, live, zones, changed, domestic) {
  const fields = box();
  const value = existing ?? live;
  const defaultZone = domestic ? 'JST' : 'AoE';
  const text = el('small');
  let read;
  if (key.startsWith('deadlines.')) {
    const date = input(value?.date || value?.value?.slice(0,10),'date');
    fields.append(label('日付',date));
    read = () => ({date:date.value});
    if (timed(key)) {
      const clock = input(existing ? existing.time : live?.value.slice(11,16));
      clock.placeholder = 'HH:MM';
      const missing = input(existing ? existing.time === null : live?.time_assumed ?? !clock.value,'checkbox');
      clock.disabled = missing.checked;
      missing.onchange = () => { clock.disabled = missing.checked; };
      const labels = zones.map(z=>z.label);
      const current = existing ? existing.tz_label : live?.tz_assumed ? null : live?.tz_label || defaultZone;
      const zone = select([...labels,'TZ不明'],current || 'TZ不明');
      if (!zone.value) zone.value = 'TZ不明';
      fields.append(label('時刻',clock),label('時刻なし',missing),label('TZ',zone));
      read = () => ({date:date.value,time:missing.checked ? null : clock.value,
                     tz_label:zone.value === 'TZ不明' ? (domestic ? 'JST' : null) : zone.value});
    }
  } else if (key === 'conference_dates') {
    const start = input(value?.start,'date'), end = input(value?.end,'date');
    fields.append(label('開始日',start),label('終了日',end));
    read = () => ({start:start.value,end:end.value});
  } else {
    const control = input(value,key.startsWith('urls.')?'url':'text');
    fields.append(label(title,control));
    read = () => control.value.trim().normalize();
  }
  function refresh() {
    if (timed(key)) {
      try { text.textContent = domestic ? (read().time ? read().time + ' ' + read().tz_label : '時刻未記載') : preview(read(),zones); }
      catch (error) { text.textContent = error.message; }
    }
    changed();
  }
  fields.oninput = refresh;
  fields.onchange = refresh;
  return {fields,text,read,refresh};
}

export function editEdition(app, series, edition, id) {
  const titles = {...(app.domestic ? domesticDeadlines : internationalDeadlines), ...eventFields};
  const saved = app.overrides.editions[id];
  const live = edition || saved;
  const fresh = !live;
  if (!app.domestic) delete titles.prefecture;
  const year = input(live?.year ?? (app.domestic ? nowYear : nowYear + 1),'number'), cycle = input(live?.cycle,'number');
  year.disabled = cycle.disabled = !fresh;
  const heading = box(button('← 開催回',()=>app.navigate(2)),el('h2',id || series.acronym + ' の開催回を追加'));
  main.replaceChildren(heading);
  const check = el('div',null,'error');
  const note = el('textarea',saved?.note);
  const actions = box();
  const lookups = [];
  const controls = {};
  const changed = new Map();
  const selected = {};
  let state;
  const autoStatus = el('div');
  main.append(panel(series.full_name,box(label('開催年',year),label(app.domestic ? '開催回番号（任意）' : 'サイクル（任意）',cycle)),autoStatus,check));
  if (edition) {
    const warnings = new Set(edition.meta.validation_warnings.map(w=>w.message));
    for (const message of warnings) main.append(el('p',message,'hint'));
  }

  function checkOrder() {
    const instants = [];
    for (const key of Object.keys(titles).slice(0,4).filter(key=>key !== "deadlines.registration")) {
      const current = published(edition,key);
      const mode = changed.get(key);
      const value = mode === 'release' ? state && automatic(state,id,key)
        : mode === 'clear' ? null : mode === 'set' ? controls[key].read() : current;
      if (!value) continue;
      try {
        const instant = timed(key) ? (value.value ? Date.parse(value.value) : previewInstant(value,app.enums.tz_labels))
          : Date.parse((value.start || value.date || value.value) + 'T23:59:59-12:00');
        if (Number.isFinite(instant)) instants.push(instant);
      } catch { /* Incomplete inputs are checked on save. */ }
    }
    check.textContent = instants.some((v,i)=>i && v<instants[i-1]) ?
      '締切と会期の順序を確認してください。保存は可能です。' : '';
  }

  for (const [key,title] of Object.entries(titles)) {
    const current = published(edition,key);
    const edit = saved?.fields[key];
    const auto = el('div');
    const comparison = box(panel('公開中',evidence(current)),panel('自動取得',auto),
                           panel('上書き',el('span',edit ? display(edit.input) : 'なし')));
    comparison.className = 'compare';
    const section = panel(title,comparison);
    main.append(section);
    const release = button('上書きを解除',()=>{
      if (!state) return;
      const value = automatic(state,id,key);
      if (confirm(title + ' を解除すると' + (value ? '「'+display(value)+'」に戻ります。' : '空欄になります。') + 'よろしいですか？'))
        selectMode('release');
    });
    release.disabled = true;
    lookups.push(()=>{
      const item = state && automatic(state,id,key);
      auto.replaceChildren(state ? evidence(item) : el('span','取得できません'));
      release.disabled = !state;
    });
    if (!app.user) continue;
    function selectMode(mode) {
      if (mode) changed.set(key,mode);
      else changed.delete(key);
      selected[key].textContent = {set:'上書き予定',clear:'空欄に変更予定',release:'解除予定'}[mode] || '';
      checkOrder();
    }
    const ctrl = editor(key,title,edit?.input,current,app.enums.tz_labels,()=>selectMode('set'),app.domestic);
    controls[key] = ctrl;
    selected[key] = el('b',null,'hint');
    if (edit?.input || current) {
      ctrl.refresh();
      changed.delete(key);
      selected[key].textContent = '';
    }
    const options = box(button('上書き',()=>selectMode('set')),button('空にする',()=>selectMode('clear')));
    if (edit) options.append(release);
    const inputs = [...ctrl.fields.querySelectorAll('input,select')];
    const initial = inputs.map(node=>({value:node.value,checked:node.checked,disabled:node.disabled}));
    options.append(button('変更を取り消す',()=>{
      inputs.forEach((node,i)=>{
        node.value = initial[i].value;
        if (node.type==='checkbox') node.checked = initial[i].checked;
        node.disabled = initial[i].disabled;
      });
      ctrl.refresh();
      selectMode(null);
    }),selected[key]);
    section.append(ctrl.fields,ctrl.text,options);
  }
  async function loadAuto() {
    autoStatus.textContent = '自動取得値を読み込み中…';
    try {
      state = await app.state();
      autoStatus.replaceChildren();
    } catch {
      autoStatus.replaceChildren('自動取得値を確認できません。',button('再取得',loadAuto));
    }
    lookups.forEach(fn=>fn());
    checkOrder();
  }
  if (fresh) {
    state = {auto_values:{}};
    lookups.forEach(fn=>fn());
  } else loadAuto();
  note.disabled = !app.user;
  main.append(panel('メモ',note),actions);
  if (!app.user) return;

  async function save(confirmOnly) {
    const y = Number(year.value), c = cycle.value ? Number(cycle.value) : null;
    if (!/^[1-9]\d{3}$/.test(year.value) || (c!==null && (!Number.isSafeInteger(c)||c<=0))) throw Error('開催年とサイクルを確認してください');
    const key = id || series.series_id + '-' + y + (c ? '-c'+c : '');
    if (fresh && app.editions.some(e=>e.id===key)) throw Error('同じ開催回が登録済みです');
    const audit = {by:app.user,at:new Date().toISOString()};
    const changes = {};
    if (confirmOnly) {
      if (changed.size || note.value !== (saved?.note || '')) throw Error('先に編集内容を保存してください');
      changes.confirmed = {...audit,snapshot_hash:await hash(snapshot(edition))};
    } else {
      for (const [field,mode] of changed) {
        if (mode !== 'set') continue;
        const v = controls[field].read();
        if (timed(field)) {
          if (v.time === '') throw Error('時刻を入力するか「時刻なし」を選んでください');
          previewInstant(v,app.enums.tz_labels);
        }
        if (field.startsWith('deadlines.') && !/^\d{4}-\d\d-\d\d$/.test(v.date)) throw Error('日付を確認してください');
        if (field === 'conference_dates' && (!v.start || !v.end || v.end < v.start)) throw Error('会期を確認してください');
        if (['place','venue','city','prefecture','country'].includes(field) && (!v || Array.from(v).length>100)) throw Error('開催地は1〜100文字で入力してください');
        if (field.startsWith('urls.') && !safe(v)) throw Error('http(s) URL を指定してください');
        changes[field] = v;
      }
    }
    const modes = new Map(changed);
    const memo = note.value || null;
    await app.save('overrides.json',key,data=>{
      const latest = data.editions[key];
      if (fresh && latest) throw Error('同じ開催回が登録済みです');
      const target = latest ?? {create:fresh,series_id:series.series_id,year:y,cycle:c,fields:{},note:null,
        ...(edition?.occurrence_id ? {occurrence_id:edition.occurrence_id} : {})};
      if (confirmOnly) target.confirmed = changes.confirmed;
      else {
        for (const [field,mode] of modes) {
          if (canonicalJson(target.fields[field] ?? null)!==canonicalJson(saved?.fields[field] ?? null))
            throw Error('同じ項目が別の画面で編集されています。入力内容を確認してください');
          if (mode==='release') delete target.fields[field];
          else target.fields[field] = {...audit,input:mode==='clear'?null:changes[field]};
        }
        if (memo !== (saved?.note ?? null)) {
          if ((target.note ?? null) !== (saved?.note ?? null)) throw Error('メモが別の画面で更新されています');
          target.note = memo;
        }
      }
      data.editions[key] = target;
    },()=>app.navigate(2));
  }
  if (edition) actions.append(button('この開催回を確認済みにする',()=>save(true)));
  actions.append(button('保存',()=>save(false),'primary'));
}
