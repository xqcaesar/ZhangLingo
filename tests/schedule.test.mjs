import test from 'node:test';
import assert from 'node:assert/strict';
import { parseTask, cstDay, monthGrid, addDays, moveMonth, calendarTarget } from '../static/js/schedule.js';

const reference = Date.parse('2026-12-27T09:00:00+08:00');
const parse = (text) => parseTask(text, reference);
test('sample parses the report title and meeting room', () => {
  assert.deepEqual(parse('周二下午3点 交项目阶段报告 会议室201'), {
    title: '交项目阶段报告',
    kind: 'todo',
    notes: '会议室201',
    dueAt: '2026-12-29T15:00',
    repeat: 'none',
  });
});
test('date math uses Beijing wall time, including year and leap boundaries', () => {
  assert.equal(cstDay(Date.parse('2026-12-31T16:00:01Z')), '2027-01-01');
  assert.equal(addDays('2028-02-28', 1), '2028-02-29');
  assert.equal(moveMonth('2026-12-31', 1), '2027-01-01');
  assert.deepEqual([monthGrid('2026-12-27')[0], monthGrid('2026-12-27').at(-1)], ['2026-11-30', '2027-01-03']);
  assert.equal(monthGrid('2021-02-01').length, 28);
  assert.equal(monthGrid('2026-03-01').length, 42);
});
test('calendar keyboard movement keeps weeks and shorter months consistent', () => {
  assert.equal(calendarTarget('2026-12-31', 'ArrowRight'), '2027-01-01');
  assert.equal(calendarTarget('2026-12-31', 'ArrowDown'), '2027-01-07');
  assert.equal(calendarTarget('2028-01-31', 'PageDown'), '2028-02-29');
  assert.equal(calendarTarget('2027-03-31', 'PageUp'), '2027-02-28');
  assert.equal(calendarTarget('2026-12-27', 'Home'), '2026-12-21');
  assert.equal(calendarTarget('2026-12-21', 'End'), '2026-12-27');
  assert.equal(calendarTarget('2026-12-21', 'Enter'), '');
});
for (const [text, expected] of [
  ['明天15:00组会', '2026-12-28T15:00'],
  ['周日8:00 取样', '2027-01-03T08:00'],
  ['今天早上8:00 取样', '2026-12-27T08:00'],
  ['下周日早上八点半 组会', '2027-01-03T08:30'],
  ['周五下午三点一刻 演讲', '2027-01-01T15:15'],
  ['后天 １６：３０ 交作业', '2026-12-29T16:30'],
  ['1月5日 提交', '2027-01-05'],
  ['2027/01/05 取样', '2027-01-05'],
  ['晚上八点半 取样', '2026-12-27T20:30'],
  ['明早9点 取样', '2026-12-28T09:00'],
  ['tomorrow at 5 PM lab meeting in Room 201', '2026-12-28T17:00'],
  ['Next Tuesday 12 am write', '2026-12-29T00:00'],
  ['Tue 12:00pm run', '2026-12-29T12:00'],
  ['每周二 3:30pm 组会 理科楼 218', '2026-12-29T15:30'],
])
  test(text, () => assert.equal(parse(text)?.dueAt, expected));
test('scope words stay intact', () => {
  assert.equal(parse('每周二 3:30pm 组会 理科楼 218').repeat, 'weekly');
  assert.equal(parse('每周二 3:30pm 组会 理科楼 218').notes, '理科楼 218');
  assert.equal(parse('每天15:00 读论文').repeat, 'daily');
  assert.equal(parse('tomorrow at 5 PM lab meeting in Room 201').notes, 'Room 201');
  assert.equal(parse('tomorrow study heat transfer in devices').title, 'study heat transfer in devices');
  assert.equal(parse('明天15:00组会').kind, 'event');
  assert.equal(parse('12月30日 长期目标 电热仿真').kind, 'goal');
});
test('avoid guessing invalid values, titles without a task, ranges and numerical prose', () => {
  for (const text of [
    '明天',
    '明早',
    '明天 25:10 试听',
    '明天 15:00-17:00 课',
    '2027-02-29 组会',
    '3D 仿真',
    '三点问题',
    '测 3:2 斜率',
    '买1/2 英寸接头',
    '提前2小时回访',
    '09:10 10:00 测试',
    '12/31/2027 取样',
  ]) {
    assert.equal(parse(text), null, text);
  }
});
