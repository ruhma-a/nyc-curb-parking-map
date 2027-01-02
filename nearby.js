// "Find parking here": asks the API (backend/) for the nearest curb to the middle of the map where a car can
// park at the chosen day and hour, and how long it stays legal. The button only appears when the page is
// served by the API; on GitHub Pages there is no API and the rest of the map works as before.
// Uses the map, day and hour defined in index.html.
(function () {
  const STAY_MINUTES = 60;
  const button = document.getElementById('find-parking');
  const results = L.layerGroup().addTo(map);

  fetch('health')
    .then(response => { button.hidden = !response.ok; })
    .catch(() => {});

  // The next time it is the chosen weekday and hour, as the API's local New York time. The current hour counts
  // as now; an hour that has already passed today means next week.
  function arrival() {
    const date = new Date();
    const today = (date.getDay() + 6) % 7;
    const daysAhead = (selectedDay - today + 7) % 7;
    const hasPassed = daysAhead === 0 && selectedHour < date.getHours();
    date.setDate(date.getDate() + (hasPassed ? 7 : daysAhead));
    const pad = number => String(number).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(selectedHour)}:00`;
  }

  function untilText(until) {
    if (!until) return 'No later restriction posted this week';
    // The API answers in New York time; read the clock as written instead of converting it to the browser's zone
    const [date, clock] = until.split('T');
    const day = ParkingRules.DAY_NAMES[(new Date(`${date}T12:00Z`).getUTCDay() + 6) % 7];
    const [hour, minute] = clock.split(':').map(Number);
    return `Until ${day} ${hour % 12 || 12}:${String(minute).padStart(2, '0')} ${hour < 12 ? 'AM' : 'PM'}`;
  }

  function popup({ properties: p }) {
    return `<strong>${escapeHtml(p.on_street)}</strong><br/>
      <small>${escapeHtml(p.from_street)} to ${escapeHtml(p.to_street)} (${escapeHtml(p.side)} side)</small><br/>
      ${escapeHtml(p.label)}, ${Math.round(p.distance_m)} m away<br/>
      <strong>${escapeHtml(untilText(p.parkable_until))}</strong>`;
  }

  async function findParking() {
    results.clearLayers();
    setMapStatus('Finding parking…');
    const { lat, lng } = map.getCenter();
    const params = new URLSearchParams({ lat, lng, at: arrival(), stay_minutes: STAY_MINUTES, limit: 10 });
    try {
      const response = await fetch(`parking/nearby?${params}`);
      if (!response.ok) throw new Error('Parking lookup failed: ' + response.status);
      const found = await response.json();
      L.geoJSON(found, {
        pane: 'search',
        style: { renderer: L.svg({ pane: 'search' }), color: '#7c3aed', weight: 9, opacity: 0.9 },
        onEachFeature: (feature, layer) => layer.bindPopup(() => popup(feature))
      }).addTo(results);
      setMapStatus(found.features.length
        ? `${found.features.length} nearest curbs with an hour of parking`
        : 'No parking for an hour within 250 m');
    } catch (error) {
      console.error(error);
      setMapStatus('Could not look up parking');
    }
  }

  button.addEventListener('click', findParking);
  document.addEventListener('parkingtimechange', () => results.clearLayers());   // found for another time
})();
