// One test per sign and moment. Written for an earlier sign parser, and kept as an independent check on rules.js.
// Run with: node --test tests/
const test = require('node:test');
const assert = require('node:assert');
const { evaluate } = require('../rules.js');

const [MON, TUE, WED, THU, FRI, SAT, SUN] = [0, 1, 2, 3, 4, 5, 6];
const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function expect(text, day, hour, wanted) {
  test(`${DAY_NAMES[day]} ${hour}:00 is ${wanted}: ${text || '(no sign)'}`, () =>
    assert.equal(evaluate(text, { day, minutes: hour * 60, monthDay: 615 }).status, wanted));
}

// Street cleaning: only the listed days, only inside the window (end is exclusive)
const sweep = 'NO PARKING (SANITATION BROOM SYMBOL) MONDAY THURSDAY 11:30AM-1PM';
expect(sweep, MON, 12, 'restricted');
expect(sweep, THU, 12, 'restricted');
expect(sweep, TUE, 12, 'open');      // not a sweeping day
expect(sweep, MON, 11, 'open');      // before 11:30
expect(sweep, MON, 13, 'open');      // 1PM is the end
expect(sweep, WED, 12, 'open');      // "MONDAY THURSDAY" is two days, not a range

// Ranges and EXCEPT
expect('NO PARKING MONDAY-FRIDAY 8AM-6PM', SAT, 10, 'open');
expect('NO PARKING MONDAY-FRIDAY 8AM-6PM', WED, 10, 'restricted');
expect('NO PARKING MON THRU FRI 8AM-6PM', FRI, 17, 'restricted');
expect('2 HMP 9AM-7PM EXCEPT SUNDAY', SUN, 12, 'open');
expect('2 HMP 9AM-7PM EXCEPT SUNDAY', SAT, 12, 'metered');
expect('2 HMP 9AM-7PM EXCEPT SUNDAY', SAT, 20, 'open');
expect('NO PARKING (SANITATION BROOM SYMBOL) 8AM-8:30AM EXCEPT SUNDAY', SUN, 8, 'open');
expect('NO PARKING (SANITATION BROOM SYMBOL) 8AM-8:30AM EXCEPT SUNDAY', MON, 8, 'restricted');

// ANYTIME means every day and hour
expect('NO STANDING ANYTIME', SUN, 3, 'restricted');
expect('NO STANDING ANYTIME', WED, 15, 'restricted');
expect('BUS STOP SIGN (BUS & HANDICAP SYMBOLS) NO STANDING W/ SINGLE ARROW', SAT, 22, 'restricted');

// School days are Monday to Friday
expect('NO STANDING SCHOOL DAYS 7AM-4PM', TUE, 9, 'restricted');
expect('NO STANDING SCHOOL DAYS 7AM-4PM', SAT, 9, 'open');
expect('NO STANDING SCHOOL DAYS 7AM-4PM', TUE, 17, 'open');

// NOON, MIDNIGHT and a first time without AM/PM
expect('NO PARKING (SANITATION BROOM SYMBOL) MOON & STARS (SYMBOLS) MONDAY THURSDAY MIDNIGHT-3AM', MON, 1, 'restricted');
expect('NO PARKING (SANITATION BROOM SYMBOL) MOON & STARS (SYMBOLS) MONDAY THURSDAY MIDNIGHT-3AM', MON, 4, 'open');
expect('2 HMP NOON-10PM EXCEPT SUNDAY', MON, 11, 'open');
expect('2 HMP NOON-10PM EXCEPT SUNDAY', MON, 12, 'metered');
expect('NO PARKING 7-10AM', MON, 9, 'restricted');

// Overnight windows spill into the next day
expect('NO PARKING FRIDAY 10PM-6AM', FRI, 23, 'restricted');
expect('NO PARKING FRIDAY 10PM-6AM', SAT, 3, 'restricted');
expect('NO PARKING FRIDAY 10PM-6AM', FRI, 3, 'open');
expect('NO PARKING FRIDAY 10PM-6AM', SAT, 23, 'open');

// Combining several signs: the strictest one that is in effect wins
const mixed = 'NO PARKING (SANITATION BROOM SYMBOL) MONDAY 8AM-9:30AM | 2 HMP 9AM-7PM EXCEPT SUNDAY';
expect(mixed, MON, 9, 'restricted');
expect(mixed, MON, 10, 'metered');
expect(mixed, SUN, 9, 'open');
expect(mixed, TUE, 8, 'open');

// A curb whose only text is a note, or nothing, has no rule on file: unknown, never open
expect('METERS ARE NOT IN EFFECT ABOVE TIMES (TO BE USED ONLY FOR CONFLICTING STREET CLEANING AND METERED PARKING REGULATIONS)', MON, 12, 'unknown');
expect('', MON, 12, 'unknown');

// Different hours for different days, and hours written before the days
const split = 'NO STANDING MONDAY-FRIDAY 7AM-7PM SATURDAY & SUNDAY 1PM-7PM';
expect(split, WED, 8, 'restricted');
expect(split, SAT, 8, 'open');
expect(split, SAT, 14, 'restricted');
expect(split, SUN, 14, 'restricted');
expect(split, WED, 20, 'open');
const hoursFirst = 'NO STANDING 7AM-6PM MON-FRI 6PM-MIDNIGHT MON-FRI';
expect(hoursFirst, TUE, 9, 'restricted');
expect(hoursFirst, TUE, 19, 'restricted');
expect(hoursFirst, SAT, 9, 'open');
expect('NO STANDING MONDAY-FRIDAY 7PM-MIDNIGHT SATURDAY & SUNDAY ALL DAY', SUN, 3, 'restricted');
expect('NO STANDING MONDAY-FRIDAY 7PM-MIDNIGHT SATURDAY & SUNDAY ALL DAY', MON, 3, 'open');
expect('NO PARKING (SANITATION BROOM SYMBOL) TUESDAY FRIDAY 10A M-11:30AM', TUE, 11, 'restricted');

// Reserved or informational signs
expect('STAR (SYMBOL) AVO POLICE DEPARTMENT', MON, 12, 'restricted');
expect('STAR (SYMBOL) AVO DEPT OF EDUCATION SCHOOL DAYS 7AM-4PM (PUBLIC SCHOOL SIGN)', MON, 9, 'restricted');
expect('STAR (SYMBOL) AVO DEPT OF EDUCATION SCHOOL DAYS 7AM-4PM (PUBLIC SCHOOL SIGN)', SUN, 9, 'open');
expect('SHARED E-SCOOTER PARKING SIGN', MON, 12, 'unknown');
expect('BACK IN ANGLE PARKING ONLY', MON, 12, 'open');
expect('WARNING THERE ARE NO TAXI DISPATCHERS AT THIS LOCATION', MON, 12, 'unknown');
