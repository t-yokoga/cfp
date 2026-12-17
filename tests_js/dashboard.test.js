import {test} from 'node:test';
import assert from 'node:assert/strict';
import {filterEditions, nextDeadline, remaining, original, localDate} from '../web/shared/time.js';

const now = Date.parse('2027-01-01T00:00:00Z');
const sample = {
  acronym:'EX', full_name:'Example Symposium', categories:['FM'],
  deadlines:{abstract:{value:'2026-12-31T23:59:59-12:00',tz_label:'AoE'},
    paper:{value:'2027-01-02T10:00:00+09:00'}}, meta:{monitoring:true}
};
test('AoE and explicit offsets cross dates and switch deadlines at the instant', () => {
  assert.equal(nextDeadline(sample, now).key, 'abstract');
  assert.equal(nextDeadline(sample, now+43200000).key, 'paper');
  assert.equal(original(sample.deadlines.abstract),'2026/12/31 23:59:59 AoE');
  assert.equal(remaining(3600000), '1時間 0分');
  assert.equal(remaining(60000), '1分');
  assert.equal(remaining(0), '締切済み');
});
test('local display observes Pacific daylight savings', () => {
  const old = process.env.TZ;
  try {
    process.env.TZ = 'America/Los_Angeles';
    assert.equal(localDate('2027-01-01T12:00:00Z'), '2027/01/01 04:00:00');
    assert.equal(localDate('2027-07-01T12:00:00Z'), '2027/07/01 05:00:00');
  } finally {
    if (old) process.env.TZ = old;
    else delete process.env.TZ;
  }
});
test('filters, search and ordering with missing or past dates', () => {
  const items = [{...sample,deadlines:{}}, {...sample,meta:{monitoring:false}},
    {...sample,deadlines:{paper:{value:'2026-12-01T12:00:00Z'}}}, sample];
  const view = options => filterEditions(items, {query:'', ...options}, now);
  assert.deepEqual(view({}).map(row=>row.edition), [sample,items[0]]);
  assert.equal(view({query:'SYMP',paused:true,closed:true}).length,4);
  assert.equal(view({category:'PL'}).length,0);
  assert.ok(view({closed:true}).at(-1).closed);
});
