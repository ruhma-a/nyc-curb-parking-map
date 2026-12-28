// Turns the text of a NYC DOT parking sign into rules, and answers "can I park here at this day and time?"
//
// This is the project's only sign parser. The map loads it as a script; Node loads it with require()
// for the tests, the accuracy score (eval/) and the database export (backend/export_rules.js).
//
//   parseSign('2 HMP MONDAY-FRIDAY 6PM-MIDNIGHT SATURDAY 8AM-MIDNIGHT')
//   -> [{ status: 'metered', label: '2-hour metered parking', season: null, schoolDays: false,
//         windows: [{ days: [0,1,2,3,4], start: 1080, end: 1440 }, { days: [5], start: 480, end: 1440 }] }]
//
// Days run Monday = 0 to Sunday = 6, and times are minutes after midnight. A window whose end is not after
// its start runs past midnight and belongs to the day it starts on.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.ParkingRules = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  const DAY_MINUTES = 1440;
  const WEEK_MINUTES = 7 * DAY_MINUTES;
  const DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
  const WEEKDAYS = [0, 1, 2, 3, 4];
  const DAY_KEYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'];
  const MONTH_KEYS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
  const MONTH_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

  // The strictest active rule decides the curb's status. An unreadable rule outranks everything
  // except a definite restriction, so the map never says "open" on a guess.
  const STATUS_RANK = { restricted: 3, unknown: 2, metered: 1, open: 0 };

  // --- vocabulary -------------------------------------------------------------------------------

  const DAY = '(?:MON(?:DAY)?|TUE(?:S(?:DAY)?)?|WED(?:NESDAY)?|THU(?:R(?:S(?:DAY)?)?)?|FRI(?:DAY)?|SAT(?:URDAY)?|SUN(?:DAY)?)';
  const DAY_ITEM = `(?:${DAY}(?:\\s*(?:-|THRU|TO)\\s*${DAY})?|HOLIDAYS?)`;
  const DAY_LIST = `\\b${DAY_ITEM}(?:(?:\\s*[&,]\\s*|\\s+AND\\s+|\\s+)${DAY_ITEM})*\\b`;
  const CLOCK = '\\d{1,2}(?::\\d{2})?';
  const TIME_RANGE = `\\b${CLOCK}\\s*(?:AM|PM)?\\s*(?:-|TO|THRU|\\s)\\s*${CLOCK}\\s*(?:AM|PM)\\b`;
  const MONTH = '(?:JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|AUG(?:UST)?|SEPT?(?:EMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)';
  const SEASON = `\\b${MONTH}(?:\\s+\\d{1,2})?\\s*(?:-|TO|THRU)\\s*${MONTH}(?:\\s+\\d{1,2}(?![\\d:]|\\s*[AP]M))?\\b`;

  // Curb set aside for particular vehicles: an ordinary car may not park there while the rule is on
  const RESERVED = [
    ['Truck loading only', 'TRUCK?\\s+LOADING ONLY'],
    ['Market vehicles only', '(?:FARMERS|FLEA) MARKET(?: LOADING)? ONLY'],
    ['Loading zone', 'LOADING ONLY|NEIGHBORHOOD LOADING ZONE|HOTEL LOADING ZONE'],
    ['Bus layover only', 'BUS LAYOVER ONLY'],
    ['Taxi / for-hire vehicles only', 'TAXI(?:/FHV)? RELIEF STAND|TAXI(?: ?/ ?FHV)? STAND|TAXI/FHV|FOR[- ]HIRE VEHICLES ONLY'],
    ['Ambulance / ambulette only', '(?:AMBULANCE|AMBULETTE|ACCESS-A-RIDE) ONLY'],
    ['Doctor plates only', 'DOCTOR LICENSE PLATES ONLY'],
    ['Press plates only', 'NYP LICENSE PLATES ONLY'],
    ['Electric vehicle charging only', 'ELECTRIC VEHICLE CHARGING ONLY'],
    ['Buses only', 'BUSES ONLY'],
    ['Authorized vehicles only', 'AVO|AUTHORIZED (?:VEHICLES?|COMMUTER VANS) ONLY|ROAD TEST ONLY|(?:PERMITS?|VEHICLES WITH PERMIT) ONLY']
  ];

  const TOKEN = new RegExp([
    '(?<other>\\bOTHER TIMES\\b)',
    '(?<no>\\bN[OP] (?:STOPPING|STANDING|PARKING)\\b(?: EXCEPT COMM(?:ERCIAL)? VEHICLES METERED PARKING)?)',
    '(?<permitted>\\bPARKING PERMITTED\\b)',
    '(?<layout>\\b(?:(?:BACK IN )?(?:ANGLE|\\d+ DEG(?:REE)?)|PARALLEL) PARKING ONLY\\b)',
    '(?<limit>\\b\\d+(?:/\\d+)?\\s*(?:HMP|MMP|HP|(?:HOUR|HR|MINUTE)(?: METERED| MUNI-METER)? PARKING)\\b(?<whom>\\s+(?:COMMERCIAL VEHICLES|BUSES(?: WITH PERMIT)?) ONLY)?)',
    `(?<reserved>\\b(?:${RESERVED.map(([, pattern]) => pattern).join('|')})\\b)`,
    `(?<season>${SEASON})`,
    `(?<time>${TIME_RANGE})`,
    '(?<school>\\bSCHOOL DAYS\\b)',
    '(?<allDays>\\bALL DAYS\\b|\\bINCLUDING SUN(?:DAY)?\\b|\\bDAILY\\b)',
    '(?<allDay>\\bALL DAY\\b)',
    `(?<except>\\bEXCEPT\\s+${DAY_LIST})`,
    `(?<days>${DAY_LIST})`
  ].join('|'), 'g');

  // --- reading the pieces -----------------------------------------------------------------------

  function clean(text) {
    return String(text || '')
      .toUpperCase()
      .replace(/[–—]/g, '-')
      // Notes about older versions of the sign, not part of its rule
      .replace(/\((?:SUPERSED|REVISED|REPLACED|REQUIRES|USE )[^)]*\)?/g, ' ')
      // Typos that occur in the city's data
      .replace(/(\d)\s*([AP])\s*M\b/g, '$1$2M')
      .replace(/\bFRIW\//g, 'FRI W/')
      .replace(/\bMODAY\b/g, 'MONDAY')
      .replace(/\bTHU RSDAY\b/g, 'THURSDAY')
      .replace(/\bSTAURDAY\b/g, 'SATURDAY')
      // "3 HMP COMMERCIAL VEHICLES ONLY OTHERS NO STANDING 8AM-7PM" is one rule, on at 8AM-7PM
      .replace(/\bOTHERS NO STANDING\b/g, ' ')
      .replace(/\bNOON\b/g, '12PM')
      .replace(/\bMIDNIGHT\b/g, '12AM')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function clockToMinutes(clock, meridiem) {
    const [hour, minute] = clock.split(':').map(Number);
    return (hour % 12) * 60 + (minute || 0) + (meridiem === 'PM' ? 720 : 0);
  }

  function readTime(text) {
    const [, from, fromHalf, to, toHalf] =
      text.match(/^(\d{1,2}(?::\d{2})?)\s*(AM|PM)?\s*(?:-|TO|THRU|\s)\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)$/);
    const end = clockToMinutes(to, toHalf);
    let start = clockToMinutes(from, fromHalf || toHalf);
    // "11-1PM" means 11AM: an unmarked start is in the other half of the day if it would come after the end
    if (!fromHalf && start >= end) start = clockToMinutes(from, toHalf === 'PM' ? 'AM' : 'PM');
    return { start, end: end === 0 ? DAY_MINUTES : end };
  }

  function readDays(text) {
    const days = new Set();
    const items = text.match(new RegExp(`${DAY}(?:\\s*(?:-|THRU|TO)\\s*${DAY})?`, 'g')) || [];
    for (const item of items) {
      const [first, last] = item.match(new RegExp(DAY, 'g')).map(name => DAY_KEYS.indexOf(name.slice(0, 2)));
      let day = first;
      days.add(day);
      while (last !== undefined && day !== last) days.add(day = (day + 1) % 7);
    }
    return [...days].sort();
  }

  // {start, end} as month * 100 + day, both inclusive
  function readSeason(text) {
    const [from, to] = [...text.matchAll(new RegExp(`(${MONTH})(?:\\s+(\\d{1,2}))?`, 'g'))].map(match => ({
      month: MONTH_KEYS.indexOf(match[1].slice(0, 3)), day: match[2] && Number(match[2])
    }));
    return {
      start: (from.month + 1) * 100 + (from.day || 1),
      end: (to.month + 1) * 100 + (to.day || MONTH_DAYS[to.month])
    };
  }

  function limitLabel(text) {
    const [, amount, unit] = text.match(/^([\d/]+)\s*(\w+)/);
    if (amount === '1/2') return '30-minute parking limit';
    const size = `${amount}-${/^M/.test(unit) ? 'minute' : 'hour'}`;
    return /HMP|MMP|METER/.test(text) ? `${size} metered parking` : `${size} parking limit`;
  }

  // --- parsing ----------------------------------------------------------------------------------

  function tokenize(text) {
    return [...text.matchAll(TOKEN)].map(match => {
      const type = Object.keys(match.groups).find(name => name !== 'whom' && match.groups[name] !== undefined);
      return { type, text: match[0], whom: match.groups.whom };
    });
  }

  // One clause per rule on the sign: what it says, then the tokens saying when
  function splitClauses(tokens) {
    const clauses = [];
    let current = null;
    let otherTimes = false;
    const open = (status, label) => {
      current = { status, label, when: [], otherTimes };
      otherTimes = false;
      clauses.push(current);
    };

    for (const token of tokens) {
      if (token.type === 'other') {
        otherTimes = true;
      } else if (token.type === 'no') {
        const action = token.text.match(/STOPPING|STANDING|PARKING/)[0];
        open('restricted', `No ${action.toLowerCase()}`);
      } else if (token.type === 'permitted') {
        open('restricted', 'Parking permitted only at posted times');
        current.outside = true;
      } else if (token.type === 'layout') {
        open('open', token.text.charAt(0) + token.text.slice(1).toLowerCase());
      } else if (token.type === 'limit') {
        if (!token.whom) open('metered', limitLabel(token.text));
        else open('restricted', /BUSES/.test(token.whom) ? 'Buses only' : 'Commercial vehicles only');
      } else if (token.type === 'reserved') {
        // "NO STANDING HOTEL LOADING ZONE" is one rule, but "... OTHER TIMES HOTEL LOADING ZONE" is a second one
        if (current && !current.when.length && !otherTimes) continue;
        open('restricted', RESERVED.find(([, pattern]) => new RegExp(`^(?:${pattern})$`).test(token.text))[0]);
      } else if (current) {
        current.when.push(token);
      }
    }
    return clauses;
  }

  // Signs write days before the times ("MONDAY-FRIDAY 7AM-10AM 4PM-7PM SATURDAY 8AM-NOON")
  // or after them ("7AM-10AM 4PM-7PM EXCEPT SUNDAY").
  function readWindows(when) {
    const windows = [];
    let times = [];       // times still waiting for their days
    let days = null;      // days that the next times belong to
    let daysUsed = false;
    const add = (forDays, { start, end }) => windows.push({ days: forDays, start, end });
    const allDay = { start: 0, end: DAY_MINUTES };
    const timeIsLast = when.length > 0 && ['time', 'allDay'].includes(when[when.length - 1].type);

    const closeDays = () => {
      if (days && !daysUsed) add(days, allDay);
      days = null;
    };

    for (const token of when) {
      if (token.type === 'time' || token.type === 'allDay') {
        const time = token.type === 'time' ? readTime(token.text) : allDay;
        if (days) {
          add(days, time);
          daysUsed = true;
        } else {
          times.push(time);
        }
        continue;
      }

      const named = token.type === 'allDays' ? EVERY_DAY : token.type === 'school' ? WEEKDAYS : readDays(token.text);
      const value = token.type === 'except' ? EVERY_DAY.filter(day => !named.includes(day)) : named;
      const followsItsTimes = token.type === 'except' || token.type === 'allDays' || !timeIsLast;
      closeDays();
      if (times.length && followsItsTimes) {
        times.forEach(time => add(value, time));
        times = [];
      } else {
        times.forEach(time => add(EVERY_DAY, time));
        times = [];
        days = value;
        daysUsed = false;
      }
    }
    closeDays();
    times.forEach(time => add(EVERY_DAY, time));
    return windows;
  }

  // The hours in a week that none of the windows cover
  function complement(windows) {
    const gaps = [];
    let from = 0;
    for (const [start, end] of [...weekRanges(windows), [WEEK_MINUTES, WEEK_MINUTES]]) {
      for (let at = from; at < start;) {
        const day = Math.floor(at / DAY_MINUTES);
        const stop = Math.min(start, (day + 1) * DAY_MINUTES);
        gaps.push({ days: [day], start: at % DAY_MINUTES, end: stop - day * DAY_MINUTES });
        at = stop;
      }
      from = end;
    }
    return gaps;
  }

  const always = () => [{ days: EVERY_DAY, start: 0, end: DAY_MINUTES }];

  // Returns the rules on one sign. An empty list means the sign says nothing about parking.
  function parseSign(signText) {
    const text = clean(signText);
    // Truck, trailer and bus prohibitions do not apply to a car
    if (/PARKING PROHIBITED|\bNO BUS/.test(text)) return [];

    const clauses = splitClauses(tokenize(text));
    // Hours the city left blank ("XYY-XYY"), or hours this parser failed to read
    const unread = /XYY|XX:XX|TO BE SPECIFIED/.test(text) || /\d\s*[AP]M\b/.test(text.replace(TOKEN, ' '));

    const rules = [];
    for (const clause of clauses) {
      const seasons = clause.when.filter(token => token.type === 'season');
      // Two seasons on a sign ("JUNE-AUG ... SEPT-MAY ...") each cover the times written after them
      const parts = seasons.length > 1 ? [] : [clause.when.filter(token => token.type !== 'season')];
      if (seasons.length > 1) {
        for (const token of clause.when) {
          if (token.type === 'season') parts.push([]);
          else if (parts.length) parts[parts.length - 1].push(token);
        }
      }

      parts.forEach((when, i) => {
        let { status, label } = clause;
        let windows = readWindows(when);
        if (clause.outside && windows.length) windows = complement(windows);
        if (clause.otherTimes && !windows.length && rules.length) {
          // Out of season, "other times" is all the time
          windows = rules.some(rule => rule.season) ? always() : complement(rules.flatMap(rule => rule.windows));
        }
        // Street cleaning always has hours, and "other times" means nothing without the sign it refers to
        const needsHours = /BROOM|SANITATION SYMBOL/.test(text) || clause.outside || clause.otherTimes;
        if (status !== 'open' && (unread || (needsHours && !windows.length))) {
          status = 'unknown';
          label = `${label}, hours not recorded`;
          windows = [];
        }
        rules.push({
          status,
          label,
          windows: windows.length ? windows : always(),
          season: seasons[i] ? readSeason(seasons[i].text) : null,
          schoolDays: when.some(token => token.type === 'school')
        });
      });
    }
    return rules;
  }

  // --- evaluating -------------------------------------------------------------------------------

  // Windows as merged [start, end) minutes of the week, with Monday 00:00 = 0
  function weekRanges(windows) {
    const ranges = [];
    for (const { days, start, end } of windows) {
      const length = end > start ? end - start : end + DAY_MINUTES - start;
      for (const day of days) {
        const from = day * DAY_MINUTES + start;
        const to = from + length;
        ranges.push([from, Math.min(to, WEEK_MINUTES)]);
        if (to > WEEK_MINUTES) ranges.push([0, to - WEEK_MINUTES]);   // Sunday night into Monday
      }
    }
    ranges.sort((a, b) => a[0] - b[0]);
    const merged = [];
    for (const [from, to] of ranges) {
      const last = merged[merged.length - 1];
      if (last && from <= last[1]) last[1] = Math.max(last[1], to);
      else merged.push([from, to]);
    }
    return merged;
  }

  function inSeason(season, monthDay) {
    if (!season) return true;
    return season.start <= season.end
      ? monthDay >= season.start && monthDay <= season.end
      : monthDay >= season.start || monthDay <= season.end;
  }

  const signCache = new Map();
  function rulesFor(sign) {
    if (!signCache.has(sign)) {
      signCache.set(sign, parseSign(sign).map(rule => ({ ...rule, sign, week: weekRanges(rule.windows) })));
    }
    return signCache.get(sign);
  }

  // Each curb zone carries the text of every sign that covers it, joined with " | "
  const splitSigns = regulations => String(regulations || '').split(' | ').filter(Boolean);

  // at: { day: 0-6 from Monday, minutes: after midnight, monthDay: month * 100 + day }
  function evaluate(regulations, at) {
    const rules = splitSigns(regulations).flatMap(rulesFor);
    if (!rules.length) return { status: 'unknown', label: 'No parking rule on file', rule: null };

    const minute = at.day * DAY_MINUTES + at.minutes;
    let strictest = null;
    for (const rule of rules) {
      if (!inSeason(rule.season, at.monthDay)) continue;
      if (!rule.week.some(([from, to]) => minute >= from && minute < to)) continue;
      if (!strictest || STATUS_RANK[rule.status] > STATUS_RANK[strictest.status]) strictest = rule;
    }
    if (!strictest) return { status: 'open', label: 'Open parking', rule: null };
    return {
      status: strictest.status,
      label: strictest.label + (strictest.schoolDays ? ' (school days)' : ''),
      rule: strictest
    };
  }

  return { parseSign, weekRanges, evaluate, splitSigns, inSeason, DAY_NAMES, STATUS_RANK };
});
