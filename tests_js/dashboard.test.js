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

test('ended conferences have their own filter and remain visible through their last day in JST', () => {
  const ended = {...sample, conference_dates:{end:'2026-12-31'},
    deadlines:{paper:{value:'2026-12-30T04:00:00Z'}}};
  const endsToday = {...sample, conference_dates:{end:'2027-01-01'}};
  const view = options => filterEditions([ended, endsToday], {query:'', ...options}, now);
  assert.deepEqual(view({closed:true}).map(row=>row.edition), [endsToday]);
  assert.deepEqual(view({ended:true}).map(row=>row.edition), [endsToday,ended]);
  assert.equal(filterEditions([endsToday], {query:''}, Date.parse('2027-01-01T15:00:00Z')).length, 0);
});

test('conference start sorting works both ways and puts unscheduled conferences last', () => {
  const first = {...sample, conference_dates:{start:'2027-02-01', end:'2027-02-05'}};
  const second = {...sample, conference_dates:{start:'2027-10-01', end:'2027-10-05'}};
  const view = sort => filterEditions([sample, second, first], {query:'', sort}, now).map(row=>row.edition);
  assert.deepEqual(view('start'), [first, second, sample]);
  assert.deepEqual(view('start-desc'), [second, first, sample]);
});

test('domestic next deadline excludes participation registration unless enabled', () => {
  const domestic = {...sample, deadlines:{
    presentation:{value:'2027-02-03T17:00:00+09:00'},
    manuscript:{value:'2027-02-09T23:59:59+09:00'},
    registration:{value:'2027-02-01T23:59:59+09:00'}
  }};
  const view = deadlineFields => filterEditions([domestic], {query:'', deadlineFields}, now)[0];
  assert.equal(view(['presentation','manuscript']).next.key, 'presentation');
  assert.equal(view(['presentation','manuscript','registration']).next.key, 'registration');
});
