import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stableJson,canonicalJson,hash,snapshot} from '../web/shared/json.js';
import {diff} from '../web/shared/diff.js';
import {preview,previewInstant} from '../web/shared/time.js';
import {GitHub,automatic} from '../web/admin/github.js';
import {domesticSource,expandPattern,registration} from '../web/admin/register-series.js';

const load = path => JSON.parse(readFileSync(path,'utf8'));
const zones = load('web/shared/enums.json').tz_labels;
test('Python shared fixtures and UTC confirmation values',async()=>{
  for (const item of load('tests/fixtures/canonical/examples.json')) {
    assert.equal(canonicalJson(item.input),item.canonical);
    assert.equal(await hash(item.input),item.sha256);
  }
  assert.equal(stableJson({z:null,a:'東京'}),'{\n  "a": "東京",\n  "z": null\n}\n');
  const e = {deadlines:{paper:{value:'2027-01-01T23:59:59-12:00',time_assumed:true,tz_assumed:false}}};
  assert.equal(snapshot(e).deadlines.paper.utc,'2027-01-02T11:59:59Z');
  assert.deepEqual(snapshot(e),snapshot({...e,place:'東京'}));
});
test('preview matches Python offset and DST rules',()=>{
  const day = {date:'2027-01-01',time:'24:00',tz_label:null};
  assert.equal(preview(day,zones),'2027-01-02 20:59:59 JST  /  2027-01-01 23:59:59 AoE');
  for (const [date,zone,hour] of [['2027-01-01','PT',8],['2027-07-01','PT',7],['2027-01-01','UTC-5',5]]) {
    assert.equal(previewInstant({date,time:'00:00',tz_label:zone},zones),Date.parse(date+'T0'+hour+':00Z'));
  }
  assert.throws(()=>previewInstant({date:'2027-03-14',time:'02:30',tz_label:'PT'},zones));
});
test('line diff preserves duplicated lines',()=>{
  assert.deepEqual(diff('a\nb\na','a\nc\na'),[['remove','b'],['add','c']]);
  assert.deepEqual(diff('','東京'),[['add','東京']]);
  assert.deepEqual(diff('a\nb','a\nb'),[]);
});
test('automatic value uses source priority and distinguishes absent state',()=>{
  const options = {generic:{value:'A'},llm:{value:'B'}};
  const state = {auto_values:{id:{paper:options}}};
  assert.equal(automatic(state,'id','paper'),'A');
  options.researchr = {value:'C'};
  assert.equal(automatic(state,'id','paper'),'C');
  assert.equal(automatic(state,'missing','paper'),null);
  assert.throws(()=>automatic(null,'id','paper'));
});
for (const status of [409,422]) test('GitHub UTF-8 and conflict retry '+status,async t=>{
  let reads = 0, writes = 0;
  t.mock.method(globalThis,'fetch',async(url,opts)=>{
    assert.equal(new URL(url).origin,'https://api.github.com');
    assert.equal(opts.redirect,'error');
    if (opts.method==='GET') {
      const content = Buffer.from(JSON.stringify({note:'東京',n:++reads})).toString('base64');
      return Response.json({content,sha:String(reads)});
    }
    const body = JSON.parse(opts.body);
    assert.equal(body.sha,String(++writes));
    assert.deepEqual(JSON.parse(Buffer.from(body.content,'base64').toString()),{note:'東京会議',n:reads});
    return Response.json({}, {status:writes===1 ? status : 200});
  });
  const api = new GitHub('test','test','example');
  await api.save('overrides.json','test',data=>data.note+='会議');
  assert.equal(writes,2);
});
test('failed write stops after one retry and hides response contents',async t=>{
  const mock = t.mock.method(globalThis,'fetch',async(url,opts)=>opts.method==='GET'
    ? Response.json({content:'e30=',sha:'a'}) : new Response('sensitive',{status:409}));
  await assert.rejects(new GitHub('test','test','example').save('watchlist.json','test',()=>{}),
    e=>e.status===409 && !e.message.includes('sensitive'));
  assert.equal(mock.mock.callCount(),4);
});

test('new series can be registered with only an acronym and conference URL', () => {
  const qrs = registration(' QRS ', 'https://qrs27.example.org/', 2026);
  assert.equal(qrs.series_id, 'qrs');
  assert.equal(qrs.full_name, 'QRS');
  assert.deepEqual(qrs.categories, ['OTHER']);
  assert.deepEqual(qrs.urls_by_year, {'2027':['https://qrs27.example.org/']});
  assert.equal(qrs.active, true);
  const sat = registration('SAT', 'https://satisfiability.example.org/SAT27/', 2026);
  assert.deepEqual(sat.urls_by_year, {'2027':['https://satisfiability.example.org/SAT27/']});
  const researchr = registration('Example', 'https://conf.researchr.org/home/example-2028', 2026);
  assert.equal(researchr.platform, 'researchr');
  assert.deepEqual(Object.keys(researchr.urls_by_year), ['2028']);
  assert.deepEqual(Object.keys(registration('Example', 'https://example.org/', 2026).urls_by_year), ['2026']);
  assert.throws(() => registration('Example', 'ftp://example.org/', 2026));
  assert.equal(registration('Example', '', 2026).track_catalogs, true);
  const listing = registration('Example', 'https://conffinder.com/conference/example-2027', 2026);
  assert.deepEqual(listing.urls_by_year, {});
  assert.equal(listing.conffinder_by_year['2027'], 'https://conffinder.com/conference/example-2027');
});

test('domestic series use an official URL pattern or a selected schedule source', () => {
  assert.equal(expandPattern('https://example.org/{year}/ws{yy}', 2027), 'https://example.org/2027/ws27');
  const ieice = 'https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn';
  assert.equal(domesticSource('ieice', ieice, '', '').ieice_schedule, ieice);
  assert.throws(() => domesticSource('ieice', ieice + '&tgs_regid=meeting', '', ''));
  assert.deepEqual(domesticSource('ipsj', 'unused', ' SE ', 'presentation'), {
    domestic_source:'ipsj', ieice_schedule:null, ipsj_match:'SE', ipsj_submission:'presentation'
  });
});
