// The map's sign logic before rules.js (commit 4b90554), kept only as the baseline for eval/score.js.

// convert time token to 24h float
function parseTimeToFloat(hourStr, minStr, meridiem) {
  let h = parseInt(hourStr, 10);
  const m = minStr ? parseInt(minStr, 10) / 60 : 0;
  const mer = meridiem.toUpperCase();

  if (mer === 'PM' && h !== 12) h += 12;
  if (mer === 'AM' && h === 12) h = 0;
  return h + m;
}

// Temporal Logi. Evaluate legality at selectedHour
function evaluateCurbStatus(orderDesc, hour24) {
  const reg = (orderDesc || '').toUpperCase();

  if (!reg || reg === 'UNSPECIFIED') {
    return { status: 'unknown', label: 'Unclassified Rule', color: '#334155' };
  }

  // Check for permanent restrictions
  if (reg.includes('ANYTIME') || reg.includes('BUS STOP') || reg.includes('FIRE ZONE') || reg.includes('HYDRANT')) {
    return { status: 'restricted', label: 'No Parking / Standing', color: '#b91c1c' };
  }

  // Extract time windows
  const timeRangeRegex = /(\d{1,2})(?::(\d{2}))?\s*(AM|PM)\s*(?:-|TO|THRU|–)\s*(\d{1,2})(?::(\d{2}))?\s*(AM|PM)/gi;
  const matches = [...reg.matchAll(timeRangeRegex)];

  let isWithinRestrictedWindow = false;

  if (matches.length > 0) {
    for (const match of matches) {
      const start = parseTimeToFloat(match[1], match[2], match[3]);
      const end = parseTimeToFloat(match[4], match[5], match[6]);

      if (start <= end) {
        if (hour24 >= start && hour24 < end) isWithinRestrictedWindow = true;
      } else {
        // Overnight window
        if (hour24 >= start || hour24 < end) isWithinRestrictedWindow = true;
      }
    }

    if (!isWithinRestrictedWindow) {
      return {
        status: 'open',
        label: `Open Parking at ${hour24}:00`,
        color: '#047857'
      };
    }
  }

  if (reg.includes('NO PARKING') || reg.includes('NO STANDING') || reg.includes('NO STOPPING') || reg.includes('CLEANING') || reg.includes('BROOM')) {
    return { status: 'restricted', label: 'No Parking / Standing', color: '#b91c1c' };
  }

  if (reg.includes('METER') || reg.includes('HR') || reg.includes('LIMIT') || reg.includes('LOADING') || reg.includes('COMMERCIAL')) {
    return { status: 'metered', label: 'Metered / Time Limit', color: '#b45309' };
  }

  return { status: 'open', label: 'Open / Permitted', color: '#047857' };
}

module.exports = { legacyStatus: (sign, hour) => evaluateCurbStatus(sign, hour).status };
