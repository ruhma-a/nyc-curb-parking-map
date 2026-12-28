// Writes sign_rules.json, the rules on every sign wording in zones/, for load.py to put in the database.
// rules.js stays the only sign parser. Re-run after changing rules.js or the zone files:
//   node backend/export_rules.js
const fs = require('fs');
const path = require('path');
const { parseSign, weekRanges, splitSigns } = require('../rules.js');

const zonesDir = path.join(__dirname, '..', 'zones');
const wordings = new Set();
for (const file of fs.readdirSync(zonesDir).filter(name => /^zones_.*\.geojson$/.test(name))) {
  for (const feature of JSON.parse(fs.readFileSync(path.join(zonesDir, file), 'utf8')).features) {
    splitSigns(feature.properties.regulations).forEach(sign => wordings.add(sign));
  }
}

const rows = [...wordings].sort().map(sign => JSON.stringify(sign) + ':' + JSON.stringify(
  parseSign(sign).map(({ status, label, windows, season, schoolDays }) => ({
    status,
    label: label + (schoolDays ? ' (school days)' : ''),
    week: weekRanges(windows),
    season: season && [season.start, season.end]
  }))));
fs.writeFileSync(path.join(__dirname, 'sign_rules.json'), `{\n${rows.join(',\n')}\n}\n`);
console.log(`${wordings.size.toLocaleString()} sign wordings`);
