// For test_api.py: what rules.js says about every distinct combination of signs at some moments of the year.
// Reads {"curbs": [regulations], "moments": [{day, minutes, monthDay}]} on stdin.
const { evaluate } = require('../rules.js');
const { curbs, moments } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(curbs.map(curb => moments.map(at => {
  const { status, label } = evaluate(curb, at);
  return [status, label];
}))));
