// SafeTrip · разбор ?trip=<base64url JSON> из пульта/приложения (только чтение, ничего не пишем на сервер).
// Формат: { nodes:[{id,name,lat,lon}], factors:[{code,segment,text,level?}], risk:'danger|attention|ok', name?:string }.
// segment: число i (0-based) = участок nodes[i]→nodes[i+1]; строка 'idA>idB' (также '->', '→', ':', '|') = участок между узлами;
//          строка = id узла = участок, начинающийся в нём. Фактор, не привязавшийся к участку, на карте не рисуется — он идёт в текст сводки.
// Любая ошибка → исключение с понятным текстом: вызывающий код откатывается к обычному виду и показывает тост (не падает).
const LV = { danger: 'red', attention: 'yellow', ok: 'green', red: 'red', yellow: 'yellow', green: 'green' };
const RANK = { green: 0, yellow: 1, red: 2 };
const RED_CODES = new Set(['fuel_gap', 'sor_wet', 'vehicle_mismatch']);
// Координаты узлов графа Мангистау (резерв, если в nodes пришли строковые ID без координат в pts)
const KB_COORDS = {
  airakty: [44.324, 51.946], akshukur: [43.775, 51.064], aktau: [43.6532, 51.1975], akzhigit: [45.28, 55.665],
  bautino: [44.544, 50.244], beineu: [45.323, 55.197], beket_ata: [43.595, 54.075], beket_ata_beineu: [45.221, 55.265],
  beket_ata_tobykty: [44.274, 52.312], bokty: [43.442, 53.952], borankul: [45.775, 54.485], bozzhyra: [43.415, 54.07],
  bozzhyra_fangs: [43.428, 54.092], dchs_aktau: [43.65, 51.182], fort_shevchenko: [44.506, 50.264], kapamsai: [44.442, 51.235],
  kaplankyr: [42.75, 54.45], karaman_ata: [43.924, 51.845], karynzharyk: [42.845, 54.142], kendirli: [42.965, 52.425],
  koshkar_ata: [43.738, 51.072], kuryk: [43.199, 51.652], kyzylkup: [43.395, 53.785], mangystau_v: [43.694, 51.318],
  masat_ata: [43.835, 53.035], otpan_tau: [44.178, 51.882], sai_utes: [44.325, 53.55], saura: [44.234, 50.808],
  senek: [43.376, 53.368], shakpak_ata: [44.455, 51.12], sherkala: [44.254, 52.008], shetpe: [44.1667, 52.1167],
  shopan_ata: [43.5256, 53.3917], sisem_ata: [44.621, 53.621], sultan_epe: [44.462, 50.996], taushyk: [44.342, 51.349],
  torysh: [44.327, 51.622], tuzbair: [44.018, 53.215], zhanaozen: [43.3412, 52.8619], zharmysh: [44.142, 52.495],
  zhetybai: [43.591, 52.083], zhygylgan: [44.598, 50.806],
};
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

export function buildTrip(obj) {
  const ptsArr = Array.isArray(obj.pts) ? obj.pts : [];
  const ptsById = new Map();
  for (const p of ptsArr) if (p && typeof p === 'object' && p.id != null) ptsById.set(clean(p.id, 64), p);
  const rawNodes = Array.isArray(obj.nodes) && obj.nodes.length ? obj.nodes : ptsArr;
  const nodes = rawNodes.slice(0, 200).map((n, i) => {
    const isStr = typeof n === 'string' || typeof n === 'number';
    const rawId = isStr ? n : (n?.id ?? ptsArr[i]?.id ?? i);
    const id = clean(rawId, 64);
    const pt = (!isStr && n) || ptsById.get(id) || ptsArr[i] || {};
    const pt2 = ptsById.get(id) || ptsArr[i] || {};
    const kb = KB_COORDS[id];
    const lat = Number.isFinite(+pt?.lat) ? +pt.lat : (Number.isFinite(+pt2?.lat) ? +pt2.lat : (kb ? kb[0] : NaN));
    const lon = Number.isFinite(+pt?.lon) ? +pt.lon : (Number.isFinite(+pt2?.lon) ? +pt2.lon : (kb ? kb[1] : NaN));
    const name = clean((!isStr && n?.name) || pt2?.name || id || `#${i + 1}`, 80);
    return { id, name, lat, lon };
  });
  if (nodes.length < 2) throw new Error('trip: нужно минимум 2 узла');
  for (const n of nodes) if (!Number.isFinite(n.lat) || !Number.isFinite(n.lon) || Math.abs(n.lat) > 90 || Math.abs(n.lon) > 180) throw new Error(`trip: плохие координаты узла ${n.id}`);
  const risk = LV[obj.risk] ? obj.risk.replace('red', 'danger').replace('yellow', 'attention').replace('green', 'ok') : null;
  const tripLevel = LV[obj.risk] || null;
  const ids = new Map(nodes.map((n, i) => [n.id, i]));
  const segOf = (seg) => {
    if (typeof seg === 'number' || (typeof seg === 'string' && /^\d+$/.test(seg.trim()))) { const i = +seg; return i >= 0 && i < nodes.length - 1 ? i : -1; }
    if (typeof seg !== 'string') return -1;
    const raw = seg.slice(0, 140), s = clean(raw, 140);
    for (const rx of [/\s*(?:->|→|>|:|\|)\s*/, /\s*-\s*/]) {
      const parts = raw.split(rx).map((x) => clean(x, 64));
      if (parts.length === 2 && ids.has(parts[0]) && ids.has(parts[1])) {
        const a = ids.get(parts[0]), b = ids.get(parts[1]);
        return Math.min(a, b) < nodes.length - 1 && Math.abs(a - b) === 1 ? Math.min(a, b) : -1;
      }
    }
    if (ids.has(s)) { const i = ids.get(s); return i < nodes.length - 1 ? i : nodes.length - 2; }
    return -1;
  };
  const segLevel = new Array(nodes.length - 1).fill('green'), factors = [], loose = [];
  for (const f of (Array.isArray(obj.factors) ? obj.factors : []).slice(0, 100)) {
    const ev = f?.evidence && typeof f.evidence === 'object' ? f.evidence : null;
    const code = clean(f?.code || 'factor', 64);
    const text = clean(f?.text || (typeof f?.summary === 'string' ? f.summary : '') || code || '', 200);
    const inferredLvl = LV[f?.level] || (RED_CODES.has(code) ? 'red' : null) || tripLevel || 'yellow';
    const segCand = f?.segment ?? ev?.segment ?? ev?.edge ?? (ev?.from && ev?.to ? `${ev.from}-${ev.to}` : (ev?.place ?? ev?.node ?? f?.place));
    const level = inferredLvl, i = segOf(segCand);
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
