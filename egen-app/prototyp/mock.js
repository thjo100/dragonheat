// Prototyp: svarar med påhittade värden i stället för en riktig pump
{
const D = __DATA__;
const DAY = 86400, two = n => String(n).padStart(2, '0'), iso = d => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const noon = t => { const d = new Date(t); d.setHours(12, 0, 0, 0); return d; }, now = () => Date.now() / 1000;
// Värdena är låsta vid ett tillfälle och flyttas till idag när sidan öppnas
const off = now() - D.snap, shift = Math.round((noon(Date.now()) - noon(D.snap * 1000)) / 864e5);
const move = s => { const d = new Date(s + 'T12:00'); d.setDate(d.getDate() + shift); return iso(d); };
D.energy.days.forEach(d => { d.hours = D.hours[d.date].map(h => ({ ...h, hour: h.hour + shift * DAY })); d.date = move(d.date); });
const normal = JSON.stringify(D.status), regs = new Map(D.registers.map(r => [r[0], r])), written = {};
let status = D.status;
const json = (o, code = 200) => new Response(JSON.stringify(o), { status: code, headers: { 'Content-Type': 'application/json' } });
const known = n => Object.values(status.values).find(v => v.number === n);
const period = days => {
  const o = { ...D.energy.period };
  for (const k of ['heat_in', 'hw_in', 'add', 'unsplit', 'total', 'heat_out', 'hw_out', 'cost']) o[k] = days.reduce((a, d) => a + (d[k] || 0), 0);
  o.cop_heat = o.heat_out / o.heat_in; o.cop_hw = o.hw_out / o.hw_in; o.cop = (o.heat_out + o.hw_out) / (o.heat_in + o.hw_in);
  o.cop_system = (o.heat_out + o.hw_out + o.add) / (o.heat_in + o.hw_in + o.add);
  return o;
};
const register = ([number, title, unit, writable, min, max]) => ({ number, title, unit, writable, min, max });

window.fetch = async (url, opt) => {
  const u = new URL(url, 'http://x'), p = u.pathname, q = k => u.searchParams.get(k), n = +p.split('/').pop();
  if (p === '/api/status') return json({ ...status, updated: status.online ? now() : now() - 600 });
  if (p === '/api/guide') return json(D.guide);
  if (p === '/api/energy') { const days = D.energy.days.slice(-q('days')); return json({ ...D.energy, days, period: period(days) }); }
  if (p.startsWith('/api/energy/')) return json(D.energy.days.find(d => p.endsWith(d.date)));
  if (p === '/api/history') return json(Object.fromEntries(q('keys').split(',').filter(k => D.history[k]).map(k => [k, D.history[k].filter(x => x[0] >= D.snap - q('hours') * 3600).map(x => [x[0] + off, x[1]])])));
  if (p === '/api/events') return json(D.events.map(e => ({ ...e, ts: e.ts + off })));
  if (p === '/api/registers') { const s = q('q').toLowerCase(), w = q('writable') === 'true'; return json(D.registers.filter(r => (!s || r[1].toLowerCase().includes(s) || String(r[0]) === s) && (r[3] || !w)).map(register)); }
  if (p.startsWith('/api/garage/')) {
    const key = p.split('/').pop(), x = JSON.parse(opt.body).value, g = status.garage, get = k => g.settings.find(s => s.key === k), s = get(key);
    if (x < s.min || x > s.max) return json({ detail: `Välj ett värde från ${s.min} till ${s.max}.` }, 400);
    s.now = g[key.replace('garage_', '')] = x;
    get('garage_warn_c').min = g.critical_c + 1; get('garage_critical_c').max = Math.min(15, g.warn_c - 1);
    D.events.unshift({ ts: now() - off, level: 'change', message: `${s.group}, ${s.label.toLowerCase()}: nytt värde ${x}` });
    return json({ value: x });
  }
  if (p.startsWith('/api/add-rule/')) {
    const rule = status.add_rule, get = k => rule.settings.find(s => s.key === k), s = get(p.split('/').pop()), x = JSON.parse(opt.body).value;
    if (x < s.min || x > s.max) return json({ detail: `Välj ett värde från ${s.min} till ${s.max}.` }, 400);
    s.now = x; get('stop_c').min = Math.max(16, get('start_c').now + .5); get('start_c').max = Math.min(24, get('stop_c').now - .5);
    const room = status.values.room.value, text = `${room.toLocaleString('sv-SE', { minimumFractionDigits: 1 })} °C inne.`;
    rule.on = get('on').now === 1; rule.stopped = rule.on && room >= get('stop_c').now;
    rule.reason = !rule.on ? 'Regeln är av.' : rule.stopped ? `Elpatronen är stoppad för värme. Det är ${text}` : `Elpatronen får gå. Det är ${text}`;
    D.events.unshift({ ts: now() - off, level: 'change', message: `${s.group}, ${s.label.toLowerCase()}: nytt värde ${x}` });
    return json({ value: x });
  }
  const r = regs.get(n), v = known(n);
  if (opt?.method === 'POST') {
    const x = JSON.parse(opt.body).value;
    if (r[4] !== null && (x < r[4] || x > r[5])) return json({ detail: 'Värdet är utanför tillåtet intervall' }, 400);
    if (v) v.value = v.raw = x; else written[n] = x;
    D.events.unshift({ ts: now() - off, level: 'change', message: `${r[1]} (${n}): nytt värde ${x}` });
    return json({ value: x });
  }
  return json({ value: v ? v.value : written[n] ?? null, unit: r?.[2], text: null });
};

// Välj ett läge i listan överst för att se hur larmen ser ut
const alert = (code, level, title, message) => ({ code, level, title, message, since: now() - 1860, last_sent: now() - 1860 });
const still = s => { s.compressor.on = false; s.compressor.state_minutes = 41; s.values.compressor_freq.value = 0; s.values.compressor_power.value = 0; s.live = null; };
const SCENES = {
  normal: () => {},
  filter: s => { s.values.airflow.value = 84; s.filter_drop = 50; s.health.airflow = { state: 'bad', note: 'Under Nibes lägsta gräns' };
    s.alerts = [alert('airflow_low', 'warning', 'För lite luft genom pumpen', 'Luftflödet är 84 m³/h. Titta på filtret, ventilerna och fläkten.')]; },
  cold: s => { const g = s.garage.sensors; g.garage_air.value = 4.2; g.garage_supply.value = 7.1; g.garage_return.value = 6.8; s.garage.heat_reaches_floor = false; s.garage.lowest_24h = 4.1; s.health.garage_air = { state: 'bad', note: 'Frysrisk' };
    s.alerts = [alert('garage_freeze', 'critical', 'Frysrisk i garaget', 'Luften vid porten är 4,2 °C och har varit för kall i minst 30 minuter. Framledningen till golvet är inte heller varm. Kontrollera shunten, cirkulationspumpen och värmepumpen.')]; },
  start: s => { still(s); s.reason = 'Okänd, kontrollera pumpen'; s.values.degree_minutes.value = -520; s.health.degree_minutes = { state: 'watch', note: 'Elpatronen får hjälpa till' }; s.values.power_now.value = 0.1;
    s.alerts = [alert('compressor_idle', 'critical', 'Kompressorn står still trots värmebehov', 'Gradminuter -520. Den har inte gått på 41 min. Kan vara en löst säkring eller ett larm.')]; },
  dead: s => { s.online = false; s.health = {}; s.error = 'Kan inte ansluta till pumpen';
    s.alerts = [alert('comm_lost', 'critical', 'Värmepumpen svarar inte', 'Kontrollera säkringarna (alla tre faserna) och att pumpen har ström.')]; },
};
document.getElementById('scene').onchange = e => { status = JSON.parse(normal); SCENES[e.target.value](status); document.dispatchEvent(new Event('visibilitychange')); };
}
