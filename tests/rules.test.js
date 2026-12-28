// Run with: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const { parseSign, evaluate, weekRanges } = require('../rules.js');

const [MON, TUE, , THU, FRI, SAT, SUN] = [0, 1, 2, 3, 4, 5, 6];
const status = (signs, day, hour, monthDay = 615) =>
  evaluate(signs, { day, minutes: hour * 60, monthDay }).status;

test('a Monday-only rule applies on Monday and no other day', () => {
  const sign = 'NO PARKING (SANITATION BROOM SYMBOL) MONDAY 11:30AM-1PM';
  assert.equal(status(sign, MON, 12), 'restricted');
  for (const day of [1, 2, 3, 4, 5, 6]) assert.equal(status(sign, day, 12), 'open');
  assert.equal(status(sign, MON, 11), 'open');
  assert.equal(status(sign, MON, 13), 'open');   // the end time is not included
});

test('day ranges, lists and exceptions', () => {
  assert.equal(status('NO STANDING MONDAY-FRIDAY 4PM-7PM', FRI, 17), 'restricted');
  assert.equal(status('NO STANDING MONDAY-FRIDAY 4PM-7PM', SAT, 17), 'open');
  assert.equal(status('NO PARKING (SANITATION BROOM SYMBOL) 11AM TO 12:30PM MON & THURS', THU, 11), 'restricted');
  assert.equal(status('NO PARKING (SANITATION BROOM SYMBOL) 11AM TO 12:30PM MON & THURS', TUE, 11), 'open');
  assert.equal(status('2 HMP 9AM-7PM EXCEPT SUNDAY', SAT, 10), 'metered');
  assert.equal(status('2 HMP 9AM-7PM EXCEPT SUNDAY', SUN, 10), 'open');
  assert.equal(status('NO PARKING EXCEPT SUNDAY', SUN, 10), 'open');
});

test('each group of days keeps its own hours', () => {
  const sign = '6 HMP MONDAY-FRIDAY 6PM-MIDNIGHT SATURDAY 8AM-MIDNIGHT';
  assert.equal(status(sign, FRI, 9), 'open');
  assert.equal(status(sign, FRI, 23.5), 'metered');
  assert.equal(status(sign, SAT, 9), 'metered');
});

test("one sign's hours do not leak onto another sign", () => {
  const curb = '2 HMP 9AM-7PM EXCEPT SUNDAY | NO PARKING (SANITATION BROOM SYMBOL) TUESDAY 8AM-9AM';
  assert.equal(status(curb, TUE, 8), 'restricted');
  assert.equal(status(curb, TUE, 10), 'metered');
  assert.equal(status(curb, MON, 8), 'open');
});

test('overnight windows belong to the day they start on', () => {
  const sign = 'NO STANDING SUNDAY 10PM-5AM';
  assert.equal(status(sign, SUN, 23), 'restricted');
  assert.equal(status(sign, MON, 4), 'restricted');
  assert.equal(status(sign, SUN, 4), 'open');
  assert.deepEqual(weekRanges(parseSign(sign)[0].windows), [[0, 300], [9960, 10080]]);
});

test('seasons, including one that wraps the new year', () => {
  assert.equal(status('NO PARKING MAY 15-SEP 15 SATURDAY SUNDAY & HOLIDAYS', SAT, 12, 915), 'restricted');
  assert.equal(status('NO PARKING MAY 15-SEP 15 SATURDAY SUNDAY & HOLIDAYS', SAT, 12, 916), 'open');
  const sign = '2 HMP JUNE-AUG 8:30AM-MIDNIGHT EXCEPT SUNDAY SEPT-MAY 8:30AM-7PM EXCEPT SUNDAY';
  assert.equal(status(sign, MON, 21, 701), 'metered');
  assert.equal(status(sign, MON, 21, 101), 'open');
  assert.equal(status(sign, MON, 10, 101), 'metered');
});

test('curb reserved for other vehicles is not open to a car', () => {
  assert.equal(status('TRUCK (SYMBOL) TRUCK LOADING ONLY MONDAY-FRIDAY 8AM-6PM', MON, 9), 'restricted');
  assert.equal(status('3 HMP COMMERCIAL VEHICLES ONLY MONDAY-FRIDAY 7AM-6PM', MON, 9), 'restricted');
  assert.equal(status('3 HMP BUSES ONLY 10AM-3PM EXCEPT SUNDAY', MON, 11), 'restricted');
  assert.equal(status('TAXI HAILING (SYMBOL) TAXI / FHV STAND', MON, 11), 'restricted');
  assert.equal(status('STAR (SYMBOL) AVO DEPT OF SANITATION', SUN, 3), 'restricted');
});

test('"other times" and "permitted only" cover the rest of the week', () => {
  const sign = 'TRUCK (SYMBOL) TRUCK LOADING ONLY MONDAY-FRIDAY 7AM-6PM OTHER TIMES NO STANDING';
  assert.equal(evaluate(sign, { day: MON, minutes: 540, monthDay: 101 }).label, 'Truck loading only');
  assert.equal(evaluate(sign, { day: SUN, minutes: 540, monthDay: 101 }).label, 'No standing');
  assert.equal(status('PARKING PERMITTED WEDNESDAY 8AM-6PM ONLY', 2, 9), 'open');
  assert.equal(status('PARKING PERMITTED WEDNESDAY 8AM-6PM ONLY', 2, 19), 'restricted');
});

test('missing meridiems are inferred', () => {
  assert.equal(status('NO PARKING 4-7PM MON THRU FRI', MON, 17), 'restricted');
  assert.equal(status('NO PARKING 4-7PM MON THRU FRI', MON, 5), 'open');
  assert.deepEqual(parseSign('NO PARKING 11-1PM')[0].windows, [{ days: [0, 1, 2, 3, 4, 5, 6], start: 660, end: 780 }]);
});

test('missing information is reported as unknown, never as open', () => {
  assert.equal(status('NO PARKING (SANITATION BROOM SYMBOL)', MON, 9), 'unknown');
  assert.equal(status('NO STANDING XYY-XYY "DAY" THRU "DAY"(TIMES & DAY(S) TO BE SPECIFIED)', MON, 9), 'unknown');
  assert.equal(status('HYLAN BLVD W/ 12 O\'CLOCK ARROW', MON, 9), 'unknown');
  assert.equal(status('', MON, 9), 'unknown');
});
