// SafeTrip · разбор ?trip=<base64url JSON> из пульта/приложения (только чтение, ничего не пишем на сервер).
// Формат: { nodes:[{id,name,lat,lon}], factors:[{code,segment,text,level?}], risk:'danger|attention|ok', name?:string }.
// segment: число i (0-based) = участок nodes[i]→nodes[i+1]; строка 'idA>idB' (также '->', '→', ':', '|') = участок между узлами;
//          строка = id узла = участок, начинающийся в нём. Фактор, не привязавшийся к участку, на карте не рисуется — он идёт в текст сводки.
// Любая ошибка → исключение с понятным текстом: вызывающий код откатывается к обычному виду и показывает тост (не падает).
const LV = { danger: 'red', attention: 'yellow', ok: 'green', red: 'red', yellow: 'yellow', green: 'green' };
const RANK = { green: 0, yellow: 1, red: 2 };
// текст из URL попадает в innerHTML карточек, поэтому вычищаем разметку: < > " ' ` и управляющие символы убираем, & → «+»
const clean = (x, n = 200) => String(x ?? '').replace(/[<>"'`\u0000-\u001f]/g, '').replace(/&/g, '+').trim().slice(0, n);

export function decodeTrip(raw) {
  if (!raw) throw new Error('trip: пусто');
  if (raw.length > 40000) throw new Error('trip: слишком длинный параметр');
  let b = String(raw).trim().replace(/ /g, '+').replace(/-/g, '+').replace(/_/g, '/').replace(/=+$/, '');
  while (b.length % 4) b += '=';
  let bytes;
  try { bytes = Uint8Array.from(atob(b), (c) => c.charCodeAt(0)); } catch { throw new Error('trip: не base64url'); }
  let obj;
  try { obj = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); } catch { throw new Error('trip: не JSON (UTF-8)'); }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw new Error('trip: ожидается объект');
  return obj;
}

// терпимость к соседним форматам: узлы строками + pts:[{id,lat,lon}]; text как {ru,kk,en}
const pickText = (t) => (t && typeof t === 'object' ? (t.ru || t.en || t.kk || '') : t);
export function buildTrip(obj) {
  if (Array.isArray(obj.nodes) && obj.nodes.length && typeof obj.nodes[0] === 'string' && Array.isArray(obj.pts)) {
    const byId = new Map(obj.pts.map((p) => [p?.id, p]));
    obj = { ...obj, nodes: obj.nodes.map((id) => ({ id, name: id, ...(byId.get(id) || {}) })) };
  }
  const nodes = (Array.isArray(obj.nodes) ? obj.nodes : []).slice(0, 200).map((n, i) => ({
    id: clean(n?.id ?? i, 64), name: clean(n?.name ?? n?.id ?? `#${i + 1}`, 80), lat: +n?.lat, lon: +n?.lon,
  }));
  if (nodes.length < 2) throw new Error('trip: нужно минимум 2 узла');
  for (const n of nodes) if (!Number.isFinite(n.lat) || !Number.isFinite(n.lon) || Math.abs(n.lat) > 90 || Math.abs(n.lon) > 180) throw new Error(`trip: плохие координаты узла ${n.id}`);
  const risk = LV[obj.risk] ? obj.risk.replace('red', 'danger').replace('yellow', 'attention').replace('green', 'ok') : null;
  const tripLevel = LV[obj.risk] || null;
  const ids = new Map(nodes.map((n, i) => [n.id, i]));
  const segOf = (seg) => {
    if (typeof seg === 'number' || (typeof seg === 'string' && /^\d+$/.test(seg.trim()))) { const i = +seg; return i >= 0 && i < nodes.length - 1 ? i : -1; }
    if (typeof seg !== 'string') return -1;
    const raw = seg.slice(0, 140), parts = raw.split(/\s*(?:->|→|>|:|\|)\s*/).map((x) => clean(x, 64)), s = clean(raw, 140);
    if (parts.length === 2 && ids.has(parts[0]) && ids.has(parts[1])) { const a = ids.get(parts[0]), b = ids.get(parts[1]); return Math.min(a, b) < nodes.length - 1 && Math.abs(a - b) === 1 ? Math.min(a, b) : -1; }
    if (ids.has(s)) { const i = ids.get(s); return i < nodes.length - 1 ? i : nodes.length - 2; }
    return -1;
  };
  const segLevel = new Array(nodes.length - 1).fill('green'), factors = [], loose = [];
  for (const f of (Array.isArray(obj.factors) ? obj.factors : []).slice(0, 100)) {
    const text = clean(pickText(f?.text) || f?.code || '', 200), code = clean(f?.code || 'factor', 64);
    const level = LV[f?.level] || tripLevel || 'yellow', i = segOf(f?.segment);
    if (i < 0) { if (text) loose.push(text); continue; }
    if (RANK[level] > RANK[segLevel[i]]) segLevel[i] = level;
    const a = nodes[i], b = nodes[i + 1];
    factors.push({ code, text: text || code, level, i, c: [(a.lon + b.lon) / 2, (a.lat + b.lat) / 2], where: `${a.name} → ${b.name}` });
  }
  const worst = [...segLevel, ...factors.map((f) => f.level)].reduce((m, l) => (RANK[l] > RANK[m] ? l : m), 'green');
  const level = tripLevel || worst, name = clean(obj.name || obj.id || '', 40) || 'trip';
  const summary = [...factors.map((f) => f.text), ...loose].slice(0, 4).join(' · ');
  const route = { type: 'FeatureCollection', properties: { trip_id: name, risk: level, summary_ru: summary, summary_kk: summary, summary_en: summary, from_url: true },
    features: nodes.slice(0, -1).map((n, i) => ({ type: 'Feature', properties: { edge: `s${i}`, level: segLevel[i], surface: 'url' }, geometry: { type: 'LineString', coordinates: [[n.lon, n.lat], [nodes[i + 1].lon, nodes[i + 1].lat]] } })) };
  const risks = { type: 'FeatureCollection', features: factors.map((f) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: f.c },
    properties: { code: f.code, level: f.level, location: f.where, name_ru: f.text, name_kk: f.text, name_en: f.text, evidence: f.code, from_url: true } })) };
  return { route, risks, nodes, risk: risk || (level === 'red' ? 'danger' : level === 'yellow' ? 'attention' : 'ok'), loose };
}
