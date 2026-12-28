// Draws the signs to label by hand, and writes them to eval/sample.json.
//
// "street": 200 signs drawn at random from every sign on every curb zone, so common signs come up as often
//           as a driver meets them. Repeated wordings only need labeling once.
// "tail":   100 different wordings drawn at random from the half of the vocabulary that was held out while
//           rules.js was written. Every wording counts once, however rare, so this is the hard set.
//
// The draw is seeded, so it is repeatable. Do not redraw after seeing results.
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { splitSigns } = require('../rules.js');

const SEED = 20261228;
const STREET_SIZE = 200;
const TAIL_SIZE = 100;
const ZONES_DIR = path.join(__dirname, '..', 'zones');

// mulberry32: a small seeded random number generator
function randomFrom(seed) {
  return () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function draw(items, size, random) {
  const pool = [...items];
  for (let i = 0; i < size; i++) {
    const j = i + Math.floor(random() * (pool.length - i));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool.slice(0, size);
}

const isHeldOut = sign => crypto.createHash('sha1').update(sign).digest().at(-1) % 2 === 1;

const signs = [];
for (const file of fs.readdirSync(ZONES_DIR).filter(name => /^zones_.*\.geojson$/.test(name)).sort()) {
  for (const feature of JSON.parse(fs.readFileSync(path.join(ZONES_DIR, file), 'utf8')).features) {
    signs.push(...splitSigns(feature.properties.regulations));
  }
}
const wordings = [...new Set(signs)].sort();
const random = randomFrom(SEED);
const street = draw(signs, STREET_SIZE, random);
const tail = draw(wordings.filter(isHeldOut), TAIL_SIZE, random);
// Labeling order is shuffled so neither set is recognizable while labeling
const toLabel = draw([...new Set([...street, ...tail])], new Set([...street, ...tail]).size, random);

fs.writeFileSync(path.join(__dirname, 'sample.json'), JSON.stringify({ seed: SEED, toLabel, street, tail }, null, 1));
console.log(`${signs.length.toLocaleString()} signs on curbs, ${wordings.length.toLocaleString()} wordings`);
console.log(`${street.length} street + ${tail.length} tail = ${toLabel.length} wordings to label`);
