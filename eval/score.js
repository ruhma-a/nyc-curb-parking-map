// Compares the parser with hand labels:  node eval/score.js eval/labels.human.json
//
// A sign counts as correct only if everything matches: whether a car may park, every day, every start and end
// time, and the season. There is no partial credit.
// --write saves the report next to the labels.
const fs = require('fs');
const path = require('path');
const { parseSign, weekRanges } = require('../rules.js');
const { legacyStatus } = require('./legacy.js');

const SAMPLE = JSON.parse(fs.readFileSync(path.join(__dirname, 'sample.json'), 'utf8'));
// Misses found by the first run and fixed in rules.js since. They stay counted as wrong: a score on signs the
// parser was corrected against would flatter it.
const FIXED_SINCE_FIRST_RUN = ['3 HMP BUSES ONLY 10AM-3PM EXCEPT SUNDAY', 'TAXI HAILING (SYMBOL) TAXI / FHV STAND'];
// What each label means for an ordinary car
const KIND_STATUS = { no: 'restricted', reserved: 'restricted', limit: 'metered', ok: 'open', unknown: 'unknown' };

const minutes = clock => Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3));
const monthDay = text => Number(text.slice(0, 2)) * 100 + Number(text.slice(3));

function labelToRules(label) {
  return label.filter(rule => rule.kind !== 'none').map(rule => ({
    status: KIND_STATUS[rule.kind],
    windows: rule.windows.map(w => ({ days: w.days, start: minutes(w.start), end: minutes(w.end) })),
    season: rule.season && { start: monthDay(rule.season.start), end: monthDay(rule.season.end) }
  }));
}

// One comparable form: rules with the same meaning and season are merged, so it does not matter how they were split
function canonical(rules) {
  const merged = {};
  for (const { status, windows, season } of rules) {
    const key = `${status} ${season ? `${season.start}-${season.end}` : 'all year'}`;
    (merged[key] = merged[key] || []).push(...windows);
  }
  return Object.keys(merged).sort().map(key => `${key} ${JSON.stringify(weekRanges(merged[key]))}`).join('; ') || 'no rule';
}

// 95% Wilson interval: unlike the simple formula, it stays sensible when nearly everything is right
function wilson(correct, total) {
  const z = 1.96, p = correct / total, d = 1 + z * z / total;
  const mid = (p + z * z / (2 * total)) / d;
  const half = z * Math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / d;
  return [mid - half, Math.min(1, mid + half)];
}

// The original map ignored the day. It gets credit if it is right at every hour it could show (8 AM to 8 PM),
// on every day of a summer week.
function legacyIsCorrect(sign, truth) {
  const ranges = truth.filter(({ season }) => !season || (season.start <= season.end
    ? season.start <= 715 && season.end >= 715 : season.start <= 715 || season.end >= 715))
    .map(rule => ({ status: rule.status, week: weekRanges(rule.windows) }));
  const rank = { restricted: 3, unknown: 2, metered: 1, open: 0 };
  for (let day = 0; day < 7; day++) {
    for (let hour = 8; hour <= 20; hour++) {
      const minute = day * 1440 + hour * 60;
      const active = ranges.filter(rule => rule.week.some(([a, b]) => minute >= a && minute < b)).map(rule => rule.status);
      const expected = active.sort((a, b) => rank[b] - rank[a])[0] || 'open';
      // "Can I park?" is all that is compared: the old map called truck zones "metered"
      const canPark = status => status !== 'restricted';
      if (canPark(expected) !== canPark(legacyStatus(sign, hour))) return false;
    }
  }
  return true;
}

function main() {
  const file = process.argv[2];
  if (!file) throw new Error('Usage: node eval/score.js <labels.json> [--write]');
  const { labeler, labels } = JSON.parse(fs.readFileSync(file, 'utf8'));
  const missing = SAMPLE.toLabel.filter(sign => !labels[sign]);
  if (missing.length) console.log(`Not labeled yet, left out of the score: ${missing.length} of ${SAMPLE.toLabel.length}\n`);

  const lines = [`Labels: ${labeler}`, ''];
  const wrong = new Set();
  for (const [name, title] of [['street', 'Signs as found on the street'], ['tail', 'Held-out wordings, rare ones included']]) {
    const signs = SAMPLE[name].filter(sign => labels[sign]);
    if (!signs.length) continue;
    let correct = 0, legacy = 0;
    for (const sign of signs) {
      const truth = labelToRules(labels[sign]);
      if (!FIXED_SINCE_FIRST_RUN.includes(sign) && canonical(parseSign(sign)) === canonical(truth)) correct++;
      else wrong.add(sign);
      if (legacyIsCorrect(sign, truth)) legacy++;
    }
    const [low, high] = wilson(correct, signs.length);
    const pct = value => `${(100 * value).toFixed(1)}%`;
    lines.push(`${title}: ${correct}/${signs.length} = ${pct(correct / signs.length)} (95% CI ${pct(low)} to ${pct(high)})`);
    lines.push(`  original map, daytime can-I-park only: ${legacy}/${signs.length} = ${pct(legacy / signs.length)}`);
  }
  lines.push('', `Wrong: ${wrong.size}`);
  for (const sign of wrong) {
    lines.push(`- ${sign}`, `    label:  ${canonical(labelToRules(labels[sign]))}`, `    parser: ${canonical(parseSign(sign))}`);
    if (FIXED_SINCE_FIRST_RUN.includes(sign)) lines.push('    (missed on the first run and fixed since; still counted as wrong)');
  }

  const report = lines.join('\n') + '\n';
  console.log(report);
  if (process.argv.includes('--write')) fs.writeFileSync(file.replace(/\.json$/, '.report.txt'), report);
}

if (require.main === module) main();
module.exports = { canonical, labelToRules };
