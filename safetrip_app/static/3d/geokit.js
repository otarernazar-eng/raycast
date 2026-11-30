// SafeTrip · geokit — процедурная «массовка» Мангистау: меловые глыбы и «клыки», плиты известняка, щебень, осыпи,
// конкреции Торыша, саксаул, кустарнички (кейреук, боялыч, курчавка), подушки биюргуна/полыни, галофиты у сора.
// Всё — геометрия, без альфа-текстур (на Quest альфа-тест дорогой); свет — Lambert, AO и цвет запечены в vertex colors.
// Палитры и правила — по research/mangystau_art_spec.md (оценки [П], не замер).
//
//   const kit = makeGeoKit(THREE, { theme: 'chalk' | 'sandstone' | 'concretion', palette?: 'bozzhyra'|'tuzbair'|'sherkala'|'torysh', seed: 7 });
//   const pl  = kit.pick(ctx);                       // что поставить в точке (или null), см. комментарий у pick()
//   const B   = kit.batch(); B.add(pl, lod, x, y, z, sector); const { meshes, tris, calls } = B.build(nSectors);
//
// Как рисуется. При перестройке все предметы сливаются в несколько мешей: 2 материала (грани «рубленые» для камня и
// гладкие для растений и шаров) × N секторов вокруг игрока. Вершины уже преобразованы, поэтому вариантов сколько угодно,
// а draw calls ≤ 2·N; секторы за спиной отсекает frustum culling. Атрибут pivot (центр предмета + дальность) — шейдер
// плавно сжимает предмет к центру у границы видимости: без «выскакивания» и без пересборки каждый кадр.
// Единицы геометрии — метры. Y — вверх, +X — восток, +Z — юг (как у участка в walk.js).

const TAU = Math.PI * 2;
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const lin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
const hex = (s) => [parseInt(s.slice(1, 3), 16) / 255, parseInt(s.slice(3, 5), 16) / 255, parseInt(s.slice(5, 7), 16) / 255];
const mix3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const mul3 = (a, k) => [a[0] * k, a[1] * k, a[2] * k];

function mulberry(seed) {
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function hash3(x, y, z, s) {
  let h = Math.imul(x | 0, 374761393) ^ Math.imul(y | 0, 668265263) ^ Math.imul(z | 0, 1103515245) ^ Math.imul(s | 0, 1442695041);
  h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
function noise3(x, y, z, s) { // value noise 0..1
  const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
  let fx = x - xi, fy = y - yi, fz = z - zi; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy); fz = fz * fz * (3 - 2 * fz);
  const l = (a, b, t) => a + (b - a) * t;
  return l(l(l(hash3(xi, yi, zi, s), hash3(xi + 1, yi, zi, s), fx), l(hash3(xi, yi + 1, zi, s), hash3(xi + 1, yi + 1, zi, s), fx), fy),
    l(l(hash3(xi, yi, zi + 1, s), hash3(xi + 1, yi, zi + 1, s), fx), l(hash3(xi, yi + 1, zi + 1, s), hash3(xi + 1, yi + 1, zi + 1, s), fx), fy), fz);
}
const hashStr = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return h >>> 0; };

// ---------- палитры (sRGB albedo; mangystau_art_spec.md §2, оценки) ----------
// hard — твёрдые слои (выступают), soft — мягкие прослои (выветрены внутрь), cap — бронирующий известняк/плиты,
// shade — тинт вогнутостей (небо в тени), scree — осыпь, chip — щебень (последние — «пустынный загар»)
const PAL = {
  bozzhyra: { hard: ['#E6DFD2', '#DDD5C6', '#E2D9CB', '#D8CFBF'], soft: ['#D9B9A3', '#AEB4B4', '#CFC3AA', '#D6CDBD'], cap: '#C9B48E', shade: '#9FA3A8',
    slab: ['#C9B48E', '#BFA984', '#D1BE9A', '#B8A98E'], chip: ['#B8A98E', '#CFC3AA', '#A89A80', '#8C7A62', '#7A6A56'], scree: '#B8A98E', box: 1, fang: 0.3 },
  tuzbair: { hard: ['#E9E5DC', '#E4DFD4', '#E8E3D8', '#DED8CC'], soft: ['#D8C29A', '#C8ADA0', '#D9D2C4', '#DDD5C6'], cap: '#E2DBCD', shade: '#B7BEC8',
    slab: ['#E2DBCD', '#D8D0C0', '#E6E0D4', '#CFC6B4'], chip: ['#E2DBCD', '#D0C7B6', '#BDB3A0', '#8E8578', '#C8ADA0'], scree: '#E2DBCD', box: 0.55, fang: 0.12, round: true },
  sherkala: { hard: ['#E3D9C3', '#DCCFB5', '#E6DDCA', '#D8CCB4'], soft: ['#D2B983', '#A9AC98', '#C9AF84', '#B5A98C'], cap: '#D2B983', shade: '#8F8C88',
    slab: ['#D2B983', '#C4AE84', '#DCCDAF', '#BFA978'], chip: ['#A8977A', '#BFA978', '#9A8A70', '#6E604E', '#C4B391'], scree: '#A8977A', box: 0.8, fang: 0.1 },
  torysh: { hard: ['#C7AE82', '#B9A27C', '#C2A57E', '#B5996F'], soft: ['#B07D5E', '#A88A68', '#B89470', '#A27A5C'], cap: '#C7AE82', shade: '#8A7D70',
    slab: ['#B9A27C', '#AB9370', '#C7AE82', '#A0886A'], chip: ['#B9A27C', '#C7AE82', '#9E8464', '#5A4A3C', '#B07D5E'], scree: '#B49A7A', box: 0.7, fang: 0,
    ball: ['#7A5236', '#80583A', '#734D33', '#86603F'], ballDark: '#4E3B2E', fresh: '#B9A27C' },
};
const THEME_PAL = { chalk: 'bozzhyra', sandstone: 'sherkala', concretion: 'torysh' };
// растения конца ноября — в покое, отличаются от грунта на 5–15 % (spec §3)
const PLANT = {
  saxaul: { trunk: '#5E5446', branch: '#6E6452', old: '#8F877B', shoot: '#7D8460' },
  biyurgun: { body: '#8E8A6E', base: '#4A4636', tip: '#A6A288' },
  wormwood: { body: '#9A9C88', base: '#4E4E40', tip: '#B4B6A4' },
  tasbiyurgun: { body: '#857B66', base: '#463F33', tip: '#9C927C' },
  keireuk: { body: '#9C7B55', base: '#5A4632', tip: '#B08E66' }, boyalych: { body: '#B3A890', base: '#6A604E', tip: '#C4BAA4' },
  kurchavka: { body: '#7E7060', base: '#4A4036', tip: '#948674' }, tamarisk: { body: '#7B4A3A', base: '#4A2C22', tip: '#8E5A46' },
  sarsazan: { body: '#8A4A3E', base: '#4E2A22', tip: '#9E5A48' }, soleros: { body: '#9B3B3B', base: '#5A2424', tip: '#B04A44' },
  karabarak: { body: '#7D4A3C', base: '#46281F', tip: '#925A48' }, kermek: { body: '#A89A82', base: '#5E5444', tip: '#C0B49E' },
};

// ---------- сборщик меша (цвета sRGB до finish) ----------
class MB {
  constructor() { this.p = []; this.c = []; this.i = []; }
  get n() { return this.p.length / 3; }
  v(x, y, z, c) { this.p.push(x, y, z); this.c.push(c[0], c[1], c[2]); return this.p.length / 3 - 1; }
  tri(a, b, c) { this.i.push(a, b, c); }
  append(o, f, tint) { // f(x,y,z) → [x,y,z] (детерминант > 0 — обход сохраняется)
    const base = this.n;
    for (let k = 0; k < o.p.length; k += 3) {
      const q = f ? f(o.p[k], o.p[k + 1], o.p[k + 2]) : [o.p[k], o.p[k + 1], o.p[k + 2]];
      this.p.push(q[0], q[1], q[2]); this.c.push(o.c[k] * (tint ? tint[0] : 1), o.c[k + 1] * (tint ? tint[1] : 1), o.c[k + 2] * (tint ? tint[2] : 1));
    }
    for (const i of o.i) this.i.push(i + base);
    return this;
  }
  normalizeHeight() { let y1 = 1e-6; for (let k = 1; k < this.p.length; k += 3) y1 = Math.max(y1, this.p[k]); for (let k = 0; k < this.p.length; k++) this.p[k] /= y1; return this; }
  finish(smooth) {
    const nv = this.n, pos = new Float32Array(this.p), col = new Float32Array(nv * 3), idx = new Uint32Array(this.i);
    for (let k = 0; k < nv * 3; k++) col[k] = lin(clamp(this.c[k], 0, 1));
    let nrm = null;
    if (smooth) {
      nrm = new Float32Array(nv * 3);
      for (let t = 0; t < idx.length; t += 3) {
        const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3;
        const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
        const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        for (const q of [a, b, c]) { nrm[q] += nx; nrm[q + 1] += ny; nrm[q + 2] += nz; }
      }
      for (let k = 0; k < nv * 3; k += 3) { const L = Math.hypot(nrm[k], nrm[k + 1], nrm[k + 2]) || 1; nrm[k] /= L; nrm[k + 1] /= L; nrm[k + 2] /= L; }
    }
    let r = 0, y0 = Infinity, y1 = -Infinity;
    for (let k = 0; k < nv * 3; k += 3) { r = Math.max(r, Math.hypot(pos[k], pos[k + 2])); y0 = Math.min(y0, pos[k + 1]); y1 = Math.max(y1, pos[k + 1]); }
    return { pos, col, nrm, idx, nv, nt: idx.length / 3, r, y0, y1 };
  }
}

// кольца по высоте вокруг оси Y: rings[k] = { y, s, ox, oz, col(m,x,y,z) }; ang — по возрастанию (x=cos, z=sin) → наружные грани
function ringStack(mb, ang, rad, rings, sx, sz, top, bot, perturb) {
  const M = ang.length, id = [];
  for (let k = 0; k < rings.length; k++) {
    const R = rings[k], row = [];
    for (let m = 0; m < M; m++) {
      const r = rad[m] * R.s * (R.rm ? R.rm(ang[m]) : 1);
      let x = Math.cos(ang[m]) * r * sx + (R.ox || 0), z = Math.sin(ang[m]) * r * sz + (R.oz || 0), y = R.y;
      if (perturb) { const q = perturb(x, y, z, k, m); x = q[0]; y = q[1]; z = q[2]; }
      row.push(mb.v(x, y, z, R.col(m, x, y, z)));
    }
    id.push(row);
  }
  for (let k = 0; k < rings.length - 1; k++) for (let m = 0; m < M; m++) {
    const m1 = (m + 1) % M, A = id[k][m], B = id[k][m1], C = id[k + 1][m1], D = id[k + 1][m];
    mb.tri(A, D, C); mb.tri(A, C, B);
  }
  if (top) { const T = mb.v(top[0], top[1], top[2], top[3]), L = id[rings.length - 1]; for (let m = 0; m < M; m++) mb.tri(L[(m + 1) % M], L[m], T); }
  if (bot) { const Bv = mb.v(bot[0], bot[1], bot[2], bot[3]), L = id[0]; for (let m = 0; m < M; m++) mb.tri(L[m], L[(m + 1) % M], Bv); }
  return id;
}
// поворот Y → X → Z, масштаб (число или [sx,sy,sz]), перенос
function xf(yaw, rx, rz, s, tx, ty, tz) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cx = Math.cos(rx), sx = Math.sin(rx), cz = Math.cos(rz), sz = Math.sin(rz), S = Array.isArray(s) ? s : [s, s, s];
  return (x, y, z) => {
    x *= S[0]; y *= S[1]; z *= S[2];
    const X = cy * x + sy * z, Z = -sy * x + cy * z, Y1 = cx * y - sx * Z, Z1 = sx * y + cx * Z;
    return [cz * X - sz * Y1 + tx, sz * X + cz * Y1 + ty, Z1 + tz];
  };
}
function icosphere(detail) { // вершины общие (сглаженные нормали без швов)
  const t = (1 + Math.sqrt(5)) / 2;
  const v = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t], [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]].map((p) => { const L = Math.hypot(...p); return p.map((q) => q / L); });
  let f = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]];
  for (let d = 0; d < detail; d++) {
    const cache = new Map(), mid = (a, b) => { const k = a < b ? a * 65536 + b : b * 65536 + a; let i = cache.get(k); if (i === undefined) { const p = [(v[a][0] + v[b][0]) / 2, (v[a][1] + v[b][1]) / 2, (v[a][2] + v[b][2]) / 2], L = Math.hypot(...p); i = v.push(p.map((q) => q / L)) - 1; cache.set(k, i); } return i; };
    const nf = []; for (const [a, b, c] of f) { const ab = mid(a, b), bc = mid(b, c), ca = mid(c, a); nf.push([a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]); } f = nf;
  }
  return { v, f };
}
const ICO = [0, 1, 2, 3].map(icosphere);
function outline(rng, M, p, jitA, r0, r1) { // неправильный многоугольник: суперэллипс степени p с шумом радиуса
  const ang = [], rad = [], a0 = rng() * TAU;
  for (let m = 0; m < M; m++) {
    const a = a0 + (m + (rng() - 0.5) * jitA) / M * TAU, c = Math.abs(Math.cos(a - a0)), s = Math.abs(Math.sin(a - a0));
    ang.push(a); rad.push((r0 + rng() * (r1 - r0)) / Math.pow(Math.pow(c, p) + Math.pow(s, p), 1 / p));
  }
  return { ang, rad };
}

// ---------- камни ----------
// глыба: горизонтальные слои (spec: ритм 0.3–2 м, наклон 0–2°) — твёрдые выступают карнизами, мягкие выветрены внутрь;
// вертикальные трещины; низ темнее (−10 % и AO), вогнутости с холодным тинтом shade
function genBlock(seed, lod, o, P) {
  const rs = mulberry(seed), mb = new MB(), h = o.h, round = !!P.round;
  const shape = []; for (let L = 0; L < o.nl; L++) shape.push({ v: 0.5 + rs() * 1.0, soft: rs() < o.soft, ci: Math.floor(rs() * 4), ox: (rs() - 0.5) * 0.07, oz: (rs() - 0.5) * 0.07, s: 0.9 + rs() * 0.1 });
  if (o.capTop) shape[o.nl - 1].cap = true;
  const crackA = [rs() * TAU, rs() * TAU].slice(0, o.cracks), dipX = (rs() - 0.5) * 0.05, dipZ = (rs() - 0.5) * 0.05, nseed = Math.floor(rs() * 1e6);
  let tot = 0; for (const s of shape) tot += s.v;
  const bounds = [0]; { let acc = 0; for (const s of shape) { acc += s.v; bounds.push(acc / tot * h); } }
  const lay = lod ? (o.nl === 1 ? [shape[0]] : [shape[0], shape[o.nl - 1]]) : shape;   // LOD1: 2 слоя с теми же краями
  const lb = lod ? (o.nl === 1 ? [0, h] : [0, bounds[Math.ceil(o.nl / 2)], h]) : bounds;
  const M = lod ? 6 : 9, base = outline(mulberry(seed ^ 0x5bd1e995), M, 1 + 3.5 * (o.box ?? 1) * (P.box ?? 1), 0.6, 0.7, 1.0);
  let ang = base.ang, rad = base.rad; const crackIdx = new Set();
  if (!lod) for (const ca of crackA) { // узкая трещина: тройка вершин, средняя утоплена
    const A = [], R = []; let ins = false;
    for (let m = 0; m < ang.length; m++) {
      A.push(ang[m]); R.push(rad[m]);
      const a1 = m + 1 < ang.length ? ang[m + 1] : ang[0] + TAU, c = ang[m] + ((ca - ang[m]) % TAU + TAU) % TAU;
      if (!ins && c > ang[m] + 0.08 && c < a1 - 0.08) {
        const rr = rad[m] + ((m + 1 < rad.length ? rad[m + 1] : rad[0]) - rad[m]) * (c - ang[m]) / (a1 - ang[m]);
        A.push(c - 0.035, c, c + 0.035); R.push(rr, rr * (round ? 0.8 : 0.62), rr); ins = true; crackIdx.add(A.length - 2);
      }
    }
    ang = A; rad = R;
  }
  const shade = hex(P.shade);
  const colL = (S) => hex(S.cap ? P.cap : (S.soft ? P.soft : P.hard)[S.ci % 4]);
  const ao = (y) => 0.62 + 0.38 * sstep(-0.3 * h, 0.5 * h, y);
  const mk = (y, s, S, kind) => ({ y, s, ox: S.ox * o.w, oz: S.oz * o.d, rm: (a) => 0.9 + 0.17 * noise3(Math.cos(a) * 1.7 + S.ox * 40, S.oz * 40, Math.sin(a) * 1.7, nseed + 7), col: (m, x, yy, z) => {
    let c = colL(S); const mot = 0.92 + 0.14 * noise3(x * 4, yy * 6, z * 4, nseed);
    let k = ao(yy) * mot * (kind === 'b' ? 0.9 : kind === 't' ? 1.04 : 1);
    if (yy < 0.05 * h) k *= 0.9;                                   // низ: влага и пыль
    if (crackIdx.has(m)) c = mix3(c, shade, 0.5), k *= 0.62;          // щель — темнее и холоднее
    if (kind === 'b' && S.soft) c = mix3(c, shade, 0.18);             // под карнизом
    return mul3(c, k);
  } });
  const rings = [mk(-0.3 * h, lay[0].s * 1.04, lay[0], 'b')];
  for (let L = 0; L < lay.length; L++) {
    const S = lay[L], er = S.soft ? (round ? 0.94 : 0.89) : 1, tp0 = 1 - o.taper * (L / lay.length), tp1 = 1 - o.taper * ((L + 1) / lay.length);
    rings.push(mk(lb[L], S.s * tp0 * er * (S.soft ? 1 : 0.97), S, 'b'));
    rings.push(mk(lb[L + 1], S.s * tp1 * er, S, 't'));
  }
  const Lt = lay[lay.length - 1], sx = o.w * 0.5, sz = o.d * 0.5;
  ringStack(mb, ang, rad, rings, sx, sz, [Lt.ox * o.w, h * (1 + o.peak), Lt.oz * o.d, mul3(colL(Lt), 1.04)], [0, -0.3 * h, 0, mul3(colL(lay[0]), 0.4)],
    (x, y, z, k) => {
      const n = noise3(x * 3.1, y * 2.3, z * 3.1, nseed) - 0.5, f = 1 + n * (round ? 0.16 : 0.11);
      let yy = y + (x * dipX + z * dipZ) * (y > 0 ? 1 : 0);
      if (o.slant && k === rings.length - 1) yy += o.slant * (x / sx) * h * 0.5;
      return [x * f, yy + n * 0.03 * h, z * f];
    });
  return mb;
}
// плита (известняк бронирующего слоя): толщина 0.15–0.5 м при длине 0.4–2.5 м; фаска; верх светлее
function genSlab(seed, lod, o, P) {
  const rs = mulberry(seed), mb = new MB(), ci = Math.floor(rs() * 4), t = o.t, el = o.el, nseed = Math.floor(rs() * 1e6), stY = rs(), stA = rs(), stS = 0.55 + rs() * 0.25;
  const one = (mbx, ro, ci) => {
    const ou = outline(ro, lod ? 5 : 8, 2.4, 0.7, 0.6, 1.0), c = hex(P.slab[ci % 4]), shade = hex(P.shade);
    const R = (y, s, k, sh) => ({ y, s, col: (m, x, yy, z) => mul3(mix3(c, shade, sh), k * (0.9 + 0.16 * noise3(x * 5, 0, z * 5, nseed))) });
    const rings = lod ? [R(-t * 0.4, 0.97, 0.5, 0.3), R(t, 0.94, 0.92, 0)] : [R(-t * 0.45, 0.96, 0.48, 0.3), R(t * 0.55, 1, 0.8, 0.1), R(t, 0.9, 0.98, 0)];
    ringStack(mbx, ou.ang, ou.rad, rings, 0.5 * el, 0.5 / el, [0, t * 1.04, 0, mul3(c, 1.05)], null,
      (x, y, z) => [x, y + (noise3(x * 2, 0, z * 2, nseed + 3) - 0.5) * t * 0.5, z]);
  };
  one(mb, mulberry(seed ^ 0x9e3779b9), ci);
  if (o.stack) { const sub = new MB(); one(sub, mulberry(seed ^ 0x1234567), ci + 1); mb.append(sub, xf(stA * TAU, 0.05, -0.04, [stS, 1, stS], (stY - 0.5) * 0.2, t * 1.25, (stA - 0.5) * 0.2)); }
  if (o.broken) { const sub = new MB(); one(sub, mulberry(seed ^ 0x7654321), ci + 2); mb.append(sub, xf(stA * TAU + 1, 0.12, 0.2, [0.45, 1, 0.45], 0.62, -t * 0.1, 0.1)); }
  return mb;
}
function pebble(mb, rng, cx, cy, cz, s, flat, cols) { // обломок: куполок из 2 колец по 5 граней, неровный, тёмный низ (15 △, дна нет)
  const c = cols[Math.floor(rng() * cols.length)], a0 = rng() * TAU, M = 5, ax = 0.8 + rng() * 0.5, az = 0.8 + rng() * 0.5;
  const ring = (h, rad, dark) => { const R = []; for (let m = 0; m < M; m++) { const a = a0 + (m + (rng() - 0.5) * 0.45) * TAU / M, r = s * rad * (0.78 + rng() * 0.44);
    R.push(mb.v(cx + Math.cos(a) * r * ax, cy + s * flat * h * (0.85 + rng() * 0.3), cz + Math.sin(a) * r * az, mul3(c, dark * (0.94 + rng() * 0.12)))); } return R; };
  const R1 = ring(-0.05, 1.0, 0.55), R2 = ring(0.7, 0.62, 0.95), T = mb.v(cx + (rng() - 0.5) * s * 0.3, cy + s * flat * (1.05 + rng() * 0.2), cz + (rng() - 0.5) * s * 0.3, mul3(c, 1.06));
  for (let m = 0; m < M; m++) { const n = (m + 1) % M;
    mb.tri(R1[n], R1[m], R2[m]); mb.tri(R1[n], R2[m], R2[n]);
    mb.tri(R2[n], R2[m], T); }
}
// щебень: россыпь 2–9 см на пятне ~1 м (дальше 50 м не рисуется; мельче — это текстура грунта)
function genGravel(seed, lod, o, P) {
  const rs = mulberry(seed), mb = new MB(), cols = P.chip.map(hex), N = lod ? Math.ceil(o.n / 2.5) : o.n, pts = [];
  for (let k = 0; k < o.n; k++) pts.push([rs(), rs(), rs()]);
  pts.sort((a, b) => b[2] - a[2]);                         // LOD1 — самые крупные камешки той же россыпи
  for (let k = 0; k < N; k++) { const [u, v, w] = pts[k], a = u * TAU, r = Math.sqrt(v) * 0.5, s = 0.025 + w * w * 0.07; pebble(mb, mulberry(seed + k * 7919), Math.cos(a) * r, s * 0.15, Math.sin(a) * r, s, 0.6, cols); }
  return mb;
}
// осыпь у подножия: клин щебня (вверх по склону, −X, выше; +X — вниз), сверху обломки 0.15–1.5 м
// со степенным распределением N(>D) ∝ D^−2.2, крупные — внизу конуса (сортировка)
function genScree(seed, lod, o, P, parts) {
  const rs = mulberry(seed), mb = new MB(), nseed = Math.floor(rs() * 1e6), rub = hex(P.scree), shade = hex(P.shade);
  const zw = (x) => 0.38 + 0.32 * (x + 1) / 2;                                    // веер: узкий вверху (−X), широкий внизу
  const H = (x, z) => { const q = 1 - x * x - (z / zw(x)) * (z / zw(x)); return q > 0 ? Math.pow(q, 0.7) * (0.3 - 0.24 * x) : 0; };   // клин: выше у стены
  const ou = outline(mulberry(seed + 1), lod ? 7 : 14, 2, 0.4, 0.92, 1.0), cols = P.chip.map(hex);
  // поверхность — сама из обломков: пёстрые вершины (цвет щебня по хэшу) и бугры
  const col = (m, x, y, z) => { const hc = cols[Math.floor(hash3(Math.round(x * 40), Math.round(z * 40), 3, nseed) * cols.length)];
    return mul3(mix3(mix3(rub, hc, 0.45), shade, 0.12 * (1 - sstep(0, 0.25, y))), (0.8 + 0.28 * sstep(-0.05, 0.35, y)) * (0.84 + 0.3 * noise3(x * 14, y * 14, z * 14, nseed))); };
  ringStack(mb, ou.ang, ou.rad, (lod ? [1, 0.55] : [1, 0.84, 0.67, 0.5, 0.33, 0.16]).map((s) => ({ y: 0, s, col })), 1, 0.7, [-0.3, H(-0.3, 0) + 0.02, 0, rub], null,
    (x, y, z, k) => { const zz = z / 0.7 * zw(x); return [x, k === 0 ? -0.06 : H(x, zz) + (noise3(x * 9, 0, zz * 9, nseed + 2) - 0.5) * 0.05, zz]; });
  const nP = lod ? 6 : 12;
  for (let k = 0; k < nP; k++) {
    const D = Math.min(1, 0.12 * Math.pow(1 - rs() * 0.995, -1 / 2.2)) * (k < 2 ? 2 : 1);      // доли размера осыпи
    const along = clamp(-0.85 + D * 1.3 + (rs() - 0.5) * 0.9, -0.9, 0.9), a = (rs() - 0.5) * 1.4;
    const x = along, z = Math.sin(a) * 0.8 * zw(x) * Math.sqrt(Math.max(0, 1 - x * x)), kind = rs(), v = Math.floor(rs() * 3), yaw = rs() * TAU, tx = (rs() - 0.5) * 0.8, tz = (rs() - 0.5) * 0.8;
    const s = 0.06 + D * 0.3, part = kind < 0.55 ? parts.slab[v % parts.slab.length] : parts.block[v % parts.block.length];
    mb.append(part, xf(yaw, tx, tz, kind < 0.55 ? s : s * 0.65, x, H(x, z) - s * 0.1, z));
  }
  { const r2 = mulberry(seed + 99), n = lod ? 8 : 40; // щебень 0.1–0.5 м (при размере осыпи ~4 м): крупный — ниже по конусу
    for (let k = 0; k < n; k++) { const x = -0.9 + Math.sqrt(r2()) * 1.85, z = (r2() - 0.5) * 1.8 * zw(x) * Math.sqrt(Math.max(0, 1 - x * x)); pebble(mb, r2, x, H(x, z), z, (0.025 + r2() * 0.04) * (1.2 + 0.6 * x), 0.65, cols); } }
  return mb;
}
// конкреция Торыша: ржаво-бурая корка #7A5236, бугристая, с шелушением «луковицы»; верх выгоревший, низ и лишайник тёмные.
// spec: 70 % целые (сжатие Y 0.75–0.95), 15 % расколотые (обломки рядом), 10 % сросшиеся, 5 % утоплены на 30–60 %
function genBall(seed, lod, o, P) {
  const rs = mulberry(seed), mb = new MB(), nseed = Math.floor(rs() * 1e6), base = hex(P.ball[Math.floor(rs() * 4)]);
  const top = mix3(base, [0.70, 0.58, 0.45], 0.35), dark = hex(P.ballDark), fresh = hex(P.fresh); let det = [3, 2, 1][lod];
  const colAt = (x, y, z, R, yb) => {
    const t = sstep(yb, yb + 2 * R, y), sp = noise3(x * 2.6 / R, y * 2.6 / R, z * 2.6 / R, nseed);
    let c = mix3(base, top, t * t * 0.9); if (sp > 0.64) c = mix3(c, dark, Math.min(0.8, (sp - 0.64) * 3.5));
    return mul3(c, (0.5 + 0.5 * sstep(yb, yb + 0.8 * R, y)) * (0.9 + 0.16 * noise3(x * 7 / R, y * 7 / R, z * 7 / R, nseed + 1)));
  };
  const sphere = (R, cx, cy, cz, flat, rim) => {
    const S = ICO[det], id = [];
    for (const [x, y, z] of S.v) {
      const n = noise3(x * 2.3, y * 2.3, z * 2.3, nseed) - 0.5, peel = noise3(x * 4.5 + 7, y * 4.5, z * 4.5, nseed + 5) > 0.58 ? 0.025 : 0;
      const rr = R * (1 + n * 0.08 + peel + (rim ? 0.06 * Math.exp(-(y * y) / 0.01) : 0));
      const X = cx + x * rr, Y = cy + y * rr * flat, Z = cz + z * rr, c = colAt(X - cx, Y - cy, Z - cz, R, -R * flat);
      id.push(mb.v(X, Y, Z, peel ? mul3(c, 1.08) : c));
    }
    for (const [a, b, c] of S.f) mb.tri(id[a], id[b], id[c]);
  };
  const half = (R, f) => { // полусфера куполом вверх, скол вниз: свежий серо-жёлтый с концентрическими кольцами и тёмным ядром
    const sub = new MB(), M = [16, 10, 7][lod], K = [7, 4, 3][lod], ang = [], rad = [];
    for (let m = 0; m < M; m++) { ang.push(m / M * TAU); rad.push(1); }
    const rings = [{ y: 0, s: 0.3 * R, col: () => mix3(dark, fresh, 0.35) }];
    if (!lod) rings.push({ y: 0, s: 0.55 * R, col: () => mul3(fresh, 0.86) }, { y: 0, s: 0.78 * R, col: () => mul3(fresh, 1.02) });
    rings.push({ y: 0, s: R, col: () => mul3(mix3(fresh, base, 0.3), 0.95) });
    for (let k = 1; k < K; k++) { const ph = k / K * Math.PI / 2; rings.push({ y: Math.sin(ph) * R, s: Math.cos(ph) * R, col: (m, x, y, z) => colAt(z, x, y, R, -R) }); }
    ringStack(sub, ang, rad, rings, 1, 1, [0, R, 0, colAt(0, 0, R, R, -R)], [0, 0, 0, mix3(dark, fresh, 0.15)],
      (x, y, z) => { const k = y > 0.001 ? 1 + (noise3(x * 2.3 / R, y * 2.3 / R, z * 2.3 / R, nseed) - 0.5) * 0.08 : 1; return [x * k, y * k, z * k]; });
    mb.append(sub, f);
  };
  const R = 0.5, fl = o.flat ?? 0.88;
  if (o.kind === 'whole') sphere(R, 0, R * fl * 0.82, 0, fl, false);
  else if (o.kind === 'rim') sphere(R, 0, R * fl * 0.8, 0, fl, true);
  else if (o.kind === 'buried') sphere(R, 0, R * 0.8 * (1 - 0.45 - rs() * 0.15) * 2 - R * 0.8, 0, 0.8, false);
  else if (o.kind === 'pair') { sphere(R * 0.8, -0.17, R * 0.8 * 0.86 * 0.85, 0, 0.86, false); sphere(R * 0.58, 0.33, R * 0.58 * 0.86 * 0.8, 0.14, 0.86, false); if (!lod) { det = 2; sphere(R * 0.36, 0.05, R * 0.36 * 0.7, 0.36, 0.86, false); } }
  else if (o.kind === 'split') {
    const g = 0.05 + rs() * 0.05, tl = 0.15 + rs() * 0.25;
    half(R * 0.98, xf(0, 0, -Math.PI / 2 + tl, 1, g, R * 0.78, 0));
    half(R * 0.98, xf(0, 0, Math.PI / 2 - tl * 0.6, 1, -g, R * 0.78, 0));
    const r2 = mulberry(seed + 5), cols = [fresh, base, mix3(base, fresh, 0.5)];
    for (let k = 0; k < (lod ? 2 : 6); k++) { const a = r2() * TAU, d = 0.6 + r2() * 0.5; pebble(mb, r2, Math.cos(a) * d, 0.02, Math.sin(a) * d, 0.05 + r2() * 0.08, 0.7, cols); }
  }
  return mb;
}

// ---------- растения ----------
// тонкий трёхгранный конус-побег от (x0,y0,z0) по направлению (dx,dy,dz) единичному; рамка u = t × ref, v = u × t (как ringStack)
function cone3(mb, x0, y0, z0, dx, dy, dz, L, wd, c0, c1) {
  const ref = Math.abs(dy) < 0.9 ? [0, 1, 0] : [1, 0, 0];
  let ux = dy * ref[2] - dz * ref[1], uy = dz * ref[0] - dx * ref[2], uz = dx * ref[1] - dy * ref[0]; const ul = Math.hypot(ux, uy, uz) || 1; ux /= ul; uy /= ul; uz /= ul;
  const vx = uy * dz - uz * dy, vy = uz * dx - ux * dz, vz = ux * dy - uy * dx;
  const T = mb.v(x0 + dx * L, y0 + dy * L, z0 + dz * L, c1), id = [];
  for (let m = 0; m < 3; m++) { const b = m / 3 * TAU, cb = Math.cos(b) * wd, sb = Math.sin(b) * wd; id.push(mb.v(x0 + ux * cb + vx * sb, y0 + uy * cb + vy * sb, z0 + uz * cb + vz * sb, c0)); }
  for (let m = 0; m < 3; m++) mb.tri(id[(m + 1) % 3], id[m], T);
}
// саксаул: кривые ветвящиеся стволы от земли, бурый ствол, серые старые ветви; редкие тускло-оливковые «метёлки» побегов
function genSaxaul(seed, lod, o) {
  const rs = mulberry(seed), mb = new MB(), sides0 = lod ? 3 : 5, maxD = lod ? 1 : 2, C = PLANT.saxaul;
  const trunk = hex(C.trunk), old = hex(C.old), shoot = hex(C.shoot), branch = hex(C.branch);
  const norm = (v) => { const L = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / L, v[1] / L, v[2] / L]; };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  function chain(p, d, len, r0, depth, rr) { // ломаная с кольцами; v = u × t — угол растёт как в ringStack (наружные грани)
    const nseg = depth === 0 ? 3 : 2, sides = Math.max(3, sides0 - depth), pts = [p], dirs = [d];
    let dir = d;
    for (let s = 0; s < nseg; s++) {
      dir = norm([dir[0] + (rr() - 0.5) * 0.75, dir[1] + (rr() - 0.5) * 0.35 + 0.05, dir[2] + (rr() - 0.5) * 0.75]);
      const q = pts[pts.length - 1]; pts.push([q[0] + dir[0] * len / nseg, q[1] + dir[1] * len / nseg, q[2] + dir[2] * len / nseg]); dirs.push(dir);
    }
    const ref = Math.abs(d[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0], rows = [], r1 = r0 * 0.55;
    for (let s = 0; s <= nseg; s++) {
      const t = norm(s === 0 ? dirs[1] : dirs[s]), u = norm(cross(t, ref)), v = cross(u, t), r = r0 + (r1 - r0) * s / nseg, q = pts[s], row = [];
      const c = mul3(depth === 0 ? mix3(trunk, branch, s / nseg) : mix3(branch, old, clamp((depth - 1) / 2 + s / nseg / 3, 0, 1)), 0.72 + 0.32 * sstep(-0.05, 0.4, q[1]));
      for (let m = 0; m < sides; m++) { const a = m / sides * TAU, ca = Math.cos(a), sa = Math.sin(a); row.push(mb.v(q[0] + (u[0] * ca + v[0] * sa) * r, q[1] + (u[1] * ca + v[1] * sa) * r, q[2] + (u[2] * ca + v[2] * sa) * r, c)); }
      rows.push(row);
    }
    for (let s = 0; s < nseg; s++) for (let m = 0; m < sides; m++) { const m1 = (m + 1) % sides, A = rows[s][m], B = rows[s][m1], Cc = rows[s + 1][m1], D = rows[s + 1][m]; mb.tri(A, D, Cc); mb.tri(A, Cc, B); }
    const end = pts[nseg], ed = dirs[nseg], L = rows[nseg], tipL = depth >= maxD ? len * 0.25 : r1;
    { const T = mb.v(end[0] + ed[0] * tipL, end[1] + ed[1] * tipL, end[2] + ed[2] * tipL, old); for (let m = 0; m < L.length; m++) mb.tri(L[(m + 1) % L.length], L[m], T); }
    if (depth >= maxD) {
      // «метёлка»: пучок тонких членистых побегов, слегка поникших; у части — тускло-оливковые (живые), у остальных серые
      const live = rr() < o.clumps, nb = lod ? 3 : 4, cl = mix3(old, shoot, live ? 0.85 : 0.25);
      for (let k = 0; k < nb; k++) {
        const a = rr() * TAU, sp = 0.5 + rr() * 0.5, d = norm([ed[0] + Math.cos(a) * sp, ed[1] * 0.6 - 0.15 - rr() * 0.3, ed[2] + Math.sin(a) * sp]);
        cone3(mb, end[0], end[1], end[2], d[0], d[1], d[2], len * (0.45 + rr() * 0.35), (lod ? 0.012 : 0.008), mix3(old, cl, 0.5), mul3(cl, 1.05));
      }
      return;
    }
    for (let k = 0; k < (depth === 0 ? (lod ? 2 : 3) : 2); k++) {
      const s = k === 0 ? nseg : 1 + Math.floor(rr() * nseg), q = pts[s], a = rr() * TAU, out = 0.5 + rr() * 0.6;
      chain([q[0], q[1], q[2]], norm([dirs[s][0] + Math.cos(a) * out, dirs[s][1] + 0.2, dirs[s][2] + Math.sin(a) * out]), len * (0.62 + rr() * 0.15), r0 * (s === nseg ? 0.55 : 0.48), depth + 1, rr);
    }
  }
  const a0 = rs() * TAU;
  for (let k = 0; k < o.stems; k++) {
    const a = a0 + k / o.stems * TAU + (rs() - 0.5) * 0.8, lean = o.lean * (0.6 + rs() * 0.8);
    chain([Math.cos(a) * 0.03, -0.05, Math.sin(a) * 0.03], norm([Math.cos(a) * lean, 1, Math.sin(a) * lean]), o.len * (0.8 + rs() * 0.4), o.r * (0.7 + rs() * 0.5), 0, mulberry(seed * 31 + k));
  }
  return mb.normalizeHeight();
}
// подушка/купол: бугристый купол с зубчатым краем («пушистый» силуэт без альфы); lumps — кластер куполов
function dome(mb, lod, l, pal, nseed) {
  const sub = new MB(), S = lod ? 5 : 8, ang = [], rad = [];
  for (let m = 0; m < S; m++) { ang.push((m + l.j) / S * TAU); rad.push(1 + (m % 2 ? -1 : 1) * l.jag * (lod ? 0.4 : 1)); }
  const base = hex(pal.base), body = hex(pal.body), tip = hex(pal.tip);
  const prof = lod ? [[0, 1], [0.6, 0.72]] : [[0, 1], [0.45, 0.88], [0.85, 0.45]];
  const rings = prof.map(([fy, fr], k) => ({ y: fy * l.h - (k ? 0 : 0.03 * l.h), s: fr, col: (m, x, y, z) => {
    const t = y / l.h, c = t < 0.3 ? mix3(base, body, t / 0.3) : mix3(body, tip, (t - 0.3) / 0.7 * 0.7);
    return mul3(c, 0.88 + 0.24 * noise3(x * 11 / l.r, y * 11 / l.r, z * 11 / l.r, nseed));
  } }));
  ringStack(sub, ang, rad, rings, l.r, l.r * (l.el || 1), [0, l.h * 1.02, 0, mul3(tip, 0.95)], null,
    (x, y, z, k) => { const n = noise3(x * 6 / l.r + l.j * 9, y * 6 / l.r, z * 6 / l.r, nseed) - 0.5, f = 1 + n * 0.32; return [x * f, k ? y * (1 + n * 0.45) : y, z * f]; });
  if (!lod && l.bristle) { // щетина побегов по поверхности — «пушистый» силуэт без альфы (3 △ на побег)
    const rb = mulberry(nseed + Math.floor(l.j * 1e4));
    for (let k = 0; k < l.bristle; k++) {
      const a = rb() * TAU, ph = 0.15 + rb() * 1.2, cx = Math.cos(a) * Math.cos(ph), cz = Math.sin(a) * Math.cos(ph), cy = Math.sin(ph);
      let dx = cx / l.r, dy = cy / l.h + 0.8 / l.h, dz = cz / l.r; const L = Math.hypot(dx, dy, dz); dx /= L; dy /= L; dz /= L;
      cone3(sub, cx * l.r * 0.85, cy * l.h * 0.85, cz * l.r * (l.el || 1) * 0.85, dx, dy, dz, l.r * (0.35 + rb() * 0.35), l.r * 0.07, mix3(body, tip, 0.3), mul3(tip, 1.02));
    }
  }
  mb.append(sub, xf(l.j * TAU, 0, 0, 1, l.x, 0, l.z));
}
function genCushion(seed, lod, o) {
  const rs = mulberry(seed), mb = new MB(), pal = PLANT[o.sp], nseed = Math.floor(rs() * 1e6);
  let lumps = o.lumps;
  if (o.cluster) { // биюргун: кластер 3–7 подушек Ø 15–40 см, h 5–25 см (в нормированных ~1 м единицах)
    lumps = []; const n = o.cluster;
    for (let k = 0; k < n; k++) { const a = rs() * TAU, d = Math.sqrt(rs()) * 0.42, r = 0.08 + rs() * 0.12; lumps.push({ x: Math.cos(a) * d, z: Math.sin(a) * d, r, h: r * (0.5 + rs() * 0.7), jag: o.jag, bristle: o.bristle ?? 5 }); }
  }
  const js = lumps.map(() => rs()), order = lumps.map((l, k) => k).sort((a, b) => lumps[b].r - lumps[a].r);
  for (const k of lod ? order.slice(0, 3) : order) dome(mb, lod, { jag: o.jag, ...lumps[k], j: js[k] }, pal, nseed);   // LOD1 — три крупнейших
  if (o.stalks && !lod) for (let k = 0; k < o.stalks; k++) { // сухие стебли — тонкие трёхгранные шипы
    const a = rs() * TAU, r = rs() * 0.22, x = Math.cos(a) * r, z = Math.sin(a) * r, y0 = o.stalkY ?? 0.25, L = 0.2 + rs() * 0.25, lx = (rs() - 0.5) * 0.25, lz = (rs() - 0.5) * 0.25, w = 0.012;
    const T = mb.v(x + lx, y0 + L, z + lz, hex(pal.tip)), id = [];
    for (let m = 0; m < 3; m++) { const b = m / 3 * TAU; id.push(mb.v(x + Math.cos(b) * w, y0, z + Math.sin(b) * w, hex(pal.body))); }
    for (let m = 0; m < 3; m++) mb.tri(id[(m + 1) % 3], id[m], T);
  }
  return mb;
}
// ветвистый кустик (кейреук, боялыч, курчавка, тамариск; галофиты — карабарак, кермек, солерос): расходящиеся побеги
// (трёхгранные конусы, у длинных — по боковому побегу) и низкая «подушка» у основания
function genTwiggy(seed, lod, o) {
  const rs = mulberry(seed), mb = new MB(), pal = PLANT[o.sp], nseed = Math.floor(rs() * 1e6), N = lod ? Math.ceil(o.n / 2.5) : o.n;
  const bse = hex(pal.base), body = hex(pal.body), tip = hex(pal.tip), sh = [];
  for (let k = 0; k < o.n; k++) sh.push([rs(), rs(), rs(), rs()]);
  const blade = (...a) => cone3(mb, ...a);
  for (let k = 0; k < N; k++) {
    const [u, v, w, q] = sh[k], a = u * TAU, el = o.el0 + v * (o.el1 - o.el0), L = o.len * (0.6 + w * 0.5), wd = o.w * (lod ? 1.6 : 1);
    const dx = Math.cos(a) * Math.cos(el), dy = Math.sin(el), dz = Math.sin(a) * Math.cos(el), r0 = o.spread * w;
    const c1 = mul3(tip, 0.9 + q * 0.2);
    blade(Math.cos(a) * r0, 0.02, Math.sin(a) * r0, dx, dy, dz, L, wd, mix3(bse, body, 0.6), c1);
    if (!lod && o.side && w > 0.4) { const f = 0.45 + q * 0.2, b = a + (q - 0.5) * 1.6, e2 = el + 0.3; blade(Math.cos(a) * r0 + dx * L * f, 0.02 + dy * L * f, Math.sin(a) * r0 + dz * L * f, Math.cos(b) * Math.cos(e2), Math.sin(e2), Math.sin(b) * Math.cos(e2), L * 0.45, wd * 0.7, body, c1); }
  }
  if (o.blob) { const r = o.blob; dome(mb, lod, { x: 0, z: 0, r: r * 1.2, h: r * (o.blobH ?? 0.8), jag: 0.24, j: rs() }, pal, nseed); }
  return mb.normalizeHeight();
}

// ---------- набор ----------
export function makeGeoKit(THREE, opts = {}) {
  const theme = THEME_PAL[opts.theme] ? opts.theme : 'chalk', palName = PAL[opts.palette] ? opts.palette : THEME_PAL[theme], P = PAL[palName], seed = (opts.seed ?? 7) >>> 0;
  const t0 = performance.now(), types = {};
  const sd = (name, k) => (hashStr(name) ^ Math.imul(seed + 1, 2654435761) ^ Math.imul(k + 1, 40503)) >>> 0;
  // mat: 'flat' — грани по производным (камень), 'smooth' — нормали в вершинах; far — м, дальше не рисуется; lod0 — м, ближе — LOD0
  // lodD — [d0, d1]: ближе d0 — LOD0, ближе d1 — LOD1, дальше — LOD2 (если у типа 3 уровня, иначе LOD1)
  function def(name, mat, far, lodD, variants, gen) {
    const D = Array.isArray(lodD) ? lodD : [lodD, Infinity], L = D[1] < Infinity ? [0, 1, 2] : [0, 1];
    types[name] = { name, mat, far, lod0: D[0], lodD: D, variants: variants.map((v, k) => ({ tag: v.tag || String(k), w: v.w ?? 1, lod: L.map((l) => gen(sd(name, k), l, v, P).finish(mat === 'smooth')) })) };
  }
  const lodOf = (type, d) => { const T = types[type]; return d < T.lodD[0] ? 0 : d < T.lodD[1] ? 1 : 2; };
  const isCon = theme === 'concretion';
  def('block', 'flat', 300, 60, [
    { tag: 'squat', w: 1.25, d: 1.0, h: 0.75, nl: 4, soft: 0.4, box: 1, taper: 0.08, peak: 0.02, cracks: 1 },
    { tag: 'cube', w: 1.0, d: 0.95, h: 0.9, nl: 6, soft: 0.45, box: 1.2, taper: 0.05, peak: 0.03, cracks: 2, capTop: true },
    { tag: 'fang', w: 0.72, d: 0.6, h: 1.9, nl: 7, soft: 0.5, box: 0.6, taper: 0.38, peak: 0.07, cracks: 1, slant: 0.5 },
    { tag: 'wedge', w: 1.2, d: 0.9, h: 0.85, nl: 5, soft: 0.35, box: 1, taper: 0.1, peak: 0.0, cracks: 1, slant: 0.9 },
    { tag: 'ledge', w: 1.5, d: 1.05, h: 0.6, nl: 3, soft: 0.5, box: 0.8, taper: -0.06, peak: 0.02, cracks: 2, capTop: true },
  ], genBlock);
  def('slab', 'flat', 300, 35, [
    { tag: 'shard', t: 0.16, el: 1.0 }, { tag: 'long', t: 0.12, el: 1.5 }, { tag: 'thick', t: 0.28, el: 1.15, broken: true }, { tag: 'stack', t: 0.13, el: 1.2, stack: true },
  ], genSlab);
  def('gravel', 'flat', 50, 22, [{ n: 8 }, { n: 10 }, { n: 6 }, { n: 12 }], genGravel);
  const parts = { // заготовки для осыпи (LOD1 — чтобы осыпь не стоила как 16 глыб)
    slab: [0, 1, 2].map((k) => genSlab(sd('scree-slab', k), 1, { t: 0.12, el: 1.2 + k * 0.15 }, P)),
    block: [0, 1, 2].map((k) => genBlock(sd('scree-block', k), 1, { w: 1, d: 0.9, h: 0.75, nl: 3, soft: 0.4, box: 0.8, taper: 0.05, peak: 0, cracks: 0 }, P)),
  };
  def('scree', 'flat', 300, 60, [{}, {}, {}], (s, lod, o, P) => genScree(s, lod, o, P, parts));
  if (isCon) def('ball', 'smooth', 300, [22, 70], [
    { kind: 'whole', w: 30, flat: 0.92 }, { kind: 'whole', w: 25, flat: 0.8 }, { kind: 'rim', w: 15, flat: 0.88 },
    { kind: 'split', w: 15 }, { kind: 'pair', w: 10 }, { kind: 'buried', w: 5 },
  ], genBall);
  def('saxaul', 'smooth', 120, 35, [
    { stems: 3, lean: 0.45, len: 0.42, r: 0.035, clumps: 0.3 }, { stems: 2, lean: 0.3, len: 0.5, r: 0.042, clumps: 0.2 },
    { stems: 4, lean: 0.6, len: 0.36, r: 0.03, clumps: 0.35 }, { stems: 3, lean: 0.85, len: 0.4, r: 0.032, clumps: 0.12 },
  ], genSaxaul);
  def('shrub', 'smooth', 100, 25, [
    { tag: 'keireuk', sp: 'keireuk', n: 24, el0: 0.45, el1: 1.35, len: 0.75, w: 0.02, spread: 0.2, side: true, blob: 0.3, blobH: 0.9 },
    { tag: 'boyalych', sp: 'boyalych', n: 20, el0: 0.6, el1: 1.4, len: 0.85, w: 0.022, spread: 0.22, side: true, blob: 0.24, blobH: 0.8 },
    { tag: 'kurchavka', sp: 'kurchavka', n: 24, el0: 0.3, el1: 1.1, len: 0.65, w: 0.02, spread: 0.25, side: true, blob: 0.32, blobH: 0.8 },
    { tag: 'tamarisk', sp: 'tamarisk', n: 12, el0: 0.75, el1: 1.3, len: 1.0, w: 0.026, spread: 0.12, side: true, blob: 0.25, blobH: 1.0 },
  ], genTwiggy);
  def('cushion', 'smooth', 80, 20, [
    { tag: 'biyurgun', sp: 'biyurgun', jag: 0.14, cluster: 5 }, { tag: 'biyurgun', sp: 'biyurgun', jag: 0.12, cluster: 7 },
    { tag: 'wormwood', sp: 'wormwood', jag: 0.16, lumps: [{ x: 0, z: 0, r: 0.5, h: 0.7, bristle: 16 }], stalks: 5, stalkY: 0.5 },
    { tag: 'wormwood', sp: 'wormwood', jag: 0.14, lumps: [{ x: -0.12, z: 0, r: 0.42, h: 0.6, bristle: 12 }, { x: 0.2, z: 0.1, r: 0.32, h: 0.48, bristle: 9 }] },
    { tag: 'tasbiyurgun', sp: 'tasbiyurgun', jag: 0.22, lumps: [{ x: 0, z: 0, r: 0.5, h: 0.35, el: 0.85, bristle: 18 }] },
  ], genCushion);
  def('saltwort', 'smooth', 80, 20, [ // галофиты кромки сора: сарсазан (основной), солерос, карабарак, кермек
    { tag: 'sarsazan', sp: 'sarsazan', jag: 0.2, cluster: 6, bristle: 3, w: 3 }, { tag: 'sarsazan', sp: 'sarsazan', jag: 0.25, lumps: [{ x: 0, z: 0, r: 0.5, h: 0.25 }, { x: 0.3, z: 0.25, r: 0.3, h: 0.18 }], w: 3 },
    { tag: 'soleros', sp: 'soleros', n: 14, el0: 0.9, el1: 1.45, len: 1.0, w: 0.03, spread: 0.3, blob: 0, gen: 'twig', wgt: 1 },
    { tag: 'karabarak', sp: 'karabarak', n: 16, el0: 0.5, el1: 1.3, len: 0.9, w: 0.03, spread: 0.12, side: true, blob: 0.3, gen: 'twig' },
    { tag: 'kermek', sp: 'kermek', n: 9, el0: 0.9, el1: 1.4, len: 1.0, w: 0.022, spread: 0.08, side: true, blob: 0.28, blobH: 0.35, gen: 'twig' },
  ], (s, lod, o, P) => (o.gen === 'twig' ? genTwiggy(s, lod, o) : genCushion(s, lod, o)));

  // ---------- материалы: Lambert, vertex colors, сжатие к pivot у границы видимости ----------
  function fadeMaterial(flat) {
    const m = new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: flat });
    m.onBeforeCompile = (sh) => {
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 pivot;')
        .replace('#include <begin_vertex>', `#include <begin_vertex>
{ vec4 gkP = modelMatrix * vec4(pivot.xyz, 1.0); float gkD = length(gkP.xyz - cameraPosition);
  transformed = mix(pivot.xyz, transformed, 1.0 - smoothstep(pivot.w * 0.72, pivot.w, gkD)); }`);
      // отражённый свет от светлой пустыни: тени на камнях не «проваливаются» в чёрное
      sh.fragmentShader = sh.fragmentShader.replace('#include <aomap_fragment>', '#include <aomap_fragment>\n reflectedLight.indirectDiffuse += diffuseColor.rgb * 0.14;');
    };
    m.customProgramCacheKey = () => 'geokit' + (flat ? 'F' : 'S');
    return m;
  }
  const materials = { flat: fadeMaterial(true), smooth: fadeMaterial(false) };

  // ---------- правила расстановки (spec §5; плотности — оценки) ----------
  // ctx: { layer: 'big' (ячейки ~12 м: камни, осыпи, саксаул) | 'small' (ячейки ~4 м: подушки, кустики, щебень, мелкие плиты) | 'near' (ячейки ~3 м у ног: щебень),
  //        slope — уклон (подъём/пробег) в точке; slope30 — наибольший уклон в ~30 м вокруг;
  //        curv — h − среднее h в ~30 м (м; < 0 — понижение/подножие, > 0 — гребень/бровка); aspect — направление вниз по склону (рад; x — восток, z — юг);
  //        r, g, b — пиксель спутника 0..255; salty — точка на соре; saltNear — доля сора в ~25 м (0..1);
  //        x, z — абсолютные координаты, м (для пятен растительности и «пластов» конкреций); rnd — массив ≥ 6 чисел 0..1 }
  // → { type, variant, scale: [sx,sy,sz], yaw, tilt: [азимут наклона, угол], color: [r,g,b] (множитель, линейный), sink, far? } или null
  const vCache = new Map();
  const vIdx = (type, tags, r) => { // взвешенный выбор варианта среди подходящих по тегу (списки кэшируются)
    const key = tags ? type + ':' + tags.join(',') : type; let L = vCache.get(key);
    if (!L) { const V = types[type].variants; L = { k: [], w: [], W: 0 }; V.forEach((v, k) => { if (!tags || tags.includes(v.tag)) { L.k.push(k); L.W += v.w; L.w.push(L.W); } }); if (!L.k.length) { L.k.push(0); L.w.push(1); L.W = 1; } vCache.set(key, L); }
    const a = r * L.W; for (let i = 0; i < L.k.length; i++) if (a < L.w[i]) return L.k[i];
    return L.k[L.k.length - 1];
  };
  const rockTint = (c, r) => { // ±6 % яркости, чуть к оттенку и яркости пикселя спутника
    const m = (c.r + c.g + c.b) / 3 || 1, lum = clamp(m / 175, 0.9, 1.08), j = 0.94 + r * 0.12;
    return [Math.pow(clamp((1 + (c.r / m - 1) * 0.12) * lum * j, 0.7, 1.2), 2.2), Math.pow(clamp((1 + (c.g / m - 1) * 0.12) * lum * j, 0.7, 1.2), 2.2), Math.pow(clamp((1 + (c.b / m - 1) * 0.12) * lum * j, 0.7, 1.2), 2.2)];
  };
  const n2 = (x, z, s, k) => noise3(x / s, 0.5, z / s, k);
  const BLOCK = ['squat', 'cube', 'wedge', 'ledge'], FANG = ['fang'], LOWB = ['squat', 'cube', 'ledge'], BRINKB = ['ledge', 'squat'], BIY = ['biyurgun'], WORM = ['wormwood'], TAS = ['tasbiyurgun'],
    BROWN = ['biyurgun'], SLOPESHR = ['kurchavka', 'kurchavka', 'boyalych'], FOOTSHR = ['keireuk', 'boyalych', 'kurchavka'];
  // текущая точка (без замыканий на каждый вызов: pick зовётся ~10 тыс. раз за перестройку)
  let C = null, R = null, AZ = 0, SA = 0;
  const lerp = (a, b, p = 1) => a + Math.pow(R[1], p) * (b - a);
  const pw = (a, b, e) => a * Math.pow(1 - R[1] * (1 - Math.pow(a / b, e)), -1 / e);       // степенное a..b, N(>D) ∝ D^−e
  function rock(type, tags, size, tilt, o) {
    return { type, variant: vIdx(type, tags, R[2]), scale: [size, size, size], yaw: o && o.yaw !== undefined ? o.yaw : R[4] * TAU,
      tilt: tilt || [AZ, SA * (0.4 + R[3] * 0.5)], color: rockTint(C, R[3]), sink: o && o.sink !== undefined ? o.sink : 0.08, far: o && o.far };
  }
  function plant(type, tags, size, tiltA) { const j = 0.9 + R[3] * 0.2, t = j * j; return { type, variant: vIdx(type, tags, R[2]), scale: [size, size, size], yaw: R[4] * TAU, tilt: [AZ, tiltA || 0], color: [t, t, t], sink: 0.03 }; }
  const O_SCREE = { yaw: 0 }, O_BALL = { sink: 0.02 }, O_GRAV = { sink: 0 }, O_SMALL = { far: 60 }, O_NEARG = { sink: 0, far: 30 }, O_NEARS = { far: 30 };
  function pick(c) {
    C = c; R = c.rnd;
    const sl = c.slope || 0, s30 = Math.max(sl, c.slope30 || 0), curv = c.curv || 0, sn = c.saltNear || 0, X = c.x || 0, Z = c.z || 0;
    AZ = c.aspect ?? R[5] * TAU; SA = Math.atan(sl);
    const steep = sl > 0.6, near = s30 > 0.5, foot = !steep && near && curv < 0.3, brink = !steep && near && curv >= 0.3;
    const moist = clamp(1 - curv * 0.35, 0.3, 2.5) * (foot ? 1.6 : 1), r0 = R[0];                // влага: понижения и подножия ×, гребни ×0.3
    O_SCREE.yaw = -AZ;
    if (c.layer === 'big') {
      if (c.salty) return r0 < 0.01 ? rock('slab', null, lerp(0.3, 0.7), [AZ, 0]) : null;
      if (isCon && sl < 0.47) { // «пласт» с конкрециями: полосы 20–80 м вдоль одного направления
        const u = X * 0.8 + Z * 0.6 + (n2(X, Z, 90, 21) - 0.5) * 120, band = n2(u, 0, 45, 22);
        if (band > 0.5 && r0 < 0.36) return rock('ball', null, pw(0.6, 4.2, 1.2), [AZ, SA * 0.3], O_BALL);
        if (r0 < 0.015) return rock('ball', null, lerp(0.5, 1.5), [AZ, 0], O_BALL);
      }
      if (steep) return r0 < 0.4 ? rock('block', R[5] < P.fang ? FANG : BLOCK, pw(0.7, 3.5, 1.6), [AZ, SA * 0.5 * R[3]])
        : r0 < 0.6 ? rock('slab', null, pw(0.5, 2.0, 2), [AZ, SA * 0.85]) : r0 < 0.75 ? rock('scree', null, lerp(2.5, 4.5), [AZ, SA * 0.7], O_SCREE) : null;
      if (foot) // подножие: осыпи, отколовшиеся глыбы 1.2–6 м, плиты, саксаул
        return r0 < 0.34 ? rock('scree', null, lerp(3, 6, 1.5), [AZ, SA * 0.6], O_SCREE)
          : r0 < 0.5 ? rock('block', R[5] < P.fang * 0.5 ? FANG : BLOCK, pw(1.2, 6, 1.5), [R[5] * TAU, R[3] * 0.45])
          : r0 < 0.62 ? rock('slab', null, pw(0.5, 2.0, 2), [R[5] * TAU, R[3] * 0.35])
          : r0 < 0.62 + 0.09 * moist && sl < 0.27 ? plant('saxaul', null, lerp(1.0, 3.0, 1.3), SA * 0.2) : null;
      if (brink) return r0 < 0.55 ? rock('slab', null, pw(0.4, 2.5, 1.6), [R[5] * TAU, R[3] * 0.26]) : r0 < 0.62 ? rock('block', BRINKB, pw(0.6, 2.5, 2)) : null;
      if (sl > 0.18) return r0 < 0.12 ? rock('block', BLOCK, pw(0.35, 2.0, 2)) : r0 < 0.3 ? rock('slab', null, pw(0.35, 1.5, 2))
        : curv < -0.8 && r0 < 0.42 ? plant('saxaul', null, lerp(1.0, 2.6, 1.3), SA * 0.2) : null;
      return r0 < 0.035 ? rock('block', LOWB, pw(0.3, 1.5, 2.2)) : r0 < 0.1 ? rock('slab', null, pw(0.35, 1.2, 2), [R[5] * TAU, R[3] * 0.12])
        : curv < -0.6 && r0 < 0.1 + 0.12 * moist ? plant('saxaul', null, lerp(1.0, 3.0, 1.3)) : null;
    }
    if (c.salty) return null;
    if (c.layer === 'near') // у ног (≤ 30 м): щебень и мелкие плитки — чтобы земля вблизи не была «мылом»
      return sl > 1.2 ? null : r0 < 0.42 ? rock('gravel', null, lerp(0.7, 1.4), [AZ, SA * 0.9], O_NEARG) : r0 < 0.5 ? rock('slab', null, lerp(0.12, 0.35), [R[5] * TAU, SA * 0.8 + R[3] * 0.2], O_NEARS) : null;
    // мелкий слой (≤ ~120 м): подушки, кустарнички, галофиты, щебень, мелкие плиты
    if (sn > 0.1) { // кромка сора: галофиты пятнами (сарсазан — покрытие ~20 %), полыни и биюргуна меньше
      const hal = n2(X, Z, 9, 31) > 0.45;
      return r0 < (hal ? 0.7 : 0.3) ? plant('saltwort', null, lerp(0.25, 0.6, 1.3)) : r0 < 0.78 && sn < 0.4 ? plant('cushion', BROWN, lerp(0.7, 1.1)) : null;
    }
    if (sl > 0.85) return r0 < 0.4 ? rock('gravel', null, lerp(0.8, 1.6), [AZ, SA * 0.9], O_GRAV) : null;    // отвес: без растений
    if (sl > 0.3) return r0 < 0.06 * moist ? plant('shrub', SLOPESHR, lerp(0.35, 0.8)) : r0 < 0.4 ? rock('gravel', null, lerp(0.8, 1.5), [AZ, SA * 0.9], O_GRAV)
      : r0 < 0.55 ? rock('slab', null, lerp(0.15, 0.45), [AZ, SA * 0.85], O_SMALL) : null;
    if (r0 > 0.85) return null;                                                                     // быстрый отказ
    const patch = 0.35 + 2.1 * n2(X, Z, 22, 11) * n2(X, Z, 7, 12), veg = clamp(0.3 * patch * moist, 0, 0.75);   // пятна растительности
    if (r0 < veg) {
      if (foot && R[5] < 0.3) return plant('shrub', FOOTSHR, lerp(0.3, 1.0, 1.4));
      return R[5] < 0.6 ? plant('cushion', BIY, lerp(0.7, 1.25)) : R[5] < 0.88 ? plant('cushion', WORM, lerp(0.25, 0.5)) : plant('cushion', TAS, lerp(0.18, 0.4));
    }
    const r = (r0 - veg) / (1 - veg);
    return r < 0.22 ? rock('gravel', null, lerp(0.8, 1.5), [AZ, SA * 0.9], O_GRAV) : r < 0.3 ? rock('slab', null, lerp(0.15, 0.45), [R[5] * TAU, SA * 0.8 + R[3] * 0.15], O_SMALL) : null;
  }

  // ---------- слияние в меши ----------
  function batch() {
    const items = [];
    return {
      items,
      // pl — результат pick (или вручную); lod 0/1; x,y,z — точка на земле (м, в координатах меша); sector — номер сектора
      add(pl, lod, x, y, z, sector = 0) {
        const T = types[pl.type], LL = T.variants[pl.variant].lod, part = LL[Math.min(lod, LL.length - 1)], [sx, sy, sz] = pl.scale;
        const cy = Math.cos(pl.yaw), syw = Math.sin(pl.yaw), az = pl.tilt ? pl.tilt[0] : 0, ta = pl.tilt ? pl.tilt[1] : 0;
        const kx = Math.sin(az), kz = -Math.cos(az), c = Math.cos(ta), s = Math.sin(ta), C1 = 1 - c;
        // R = Rt (Родриг, ось k = (kx,0,kz), верх наклоняется к азимуту az) · Ry(yaw)
        const t00 = c + C1 * kx * kx, t01 = -s * kz, t02 = C1 * kx * kz, t10 = s * kz, t11 = c, t12 = -s * kx, t20 = C1 * kz * kx, t21 = s * kx, t22 = c + C1 * kz * kz;
        const r00 = t00 * cy - t02 * syw, r01 = t01, r02 = t00 * syw + t02 * cy, r10 = t10 * cy - t12 * syw, r11 = t11, r12 = t10 * syw + t12 * cy, r20 = t20 * cy - t22 * syw, r21 = t21, r22 = t20 * syw + t22 * cy;
        items.push({ part, mat: T.mat === 'flat' ? 0 : 1, sec: sector, far: Math.min(T.far, pl.far || Infinity), type: pl.type,
          m: [r00 * sx, r01 * sy, r02 * sz, r10 * sx, r11 * sy, r12 * sz, r20 * sx, r21 * sy, r22 * sz],
          n: [r00 / sx, r01 / sy, r02 / sz, r10 / sx, r11 / sy, r12 / sz, r20 / sx, r21 / sy, r22 / sz],
          t: [x, y - (pl.sink || 0) * sy * Math.max(0.05, part.y1), z], c: pl.color || [1, 1, 1], R: part.r * Math.max(sx, sz) + Math.abs(part.y1 * sy) });
      },
      build(nSec = 1) {
        const K = 2 * nSec, nv = new Int32Array(K), ni = new Int32Array(K);
        for (const it of items) { const k = it.mat * nSec + it.sec; nv[k] += it.part.nv; ni[k] += it.part.idx.length; }
        const G = [];
        for (let k = 0; k < K; k++) G.push(nv[k] ? { pos: new Float32Array(nv[k] * 3), col: new Float32Array(nv[k] * 3), piv: new Float32Array(nv[k] * 4), nrm: k >= nSec ? new Float32Array(nv[k] * 3) : null,
          idx: nv[k] > 65535 ? new Uint32Array(ni[k]) : new Uint16Array(ni[k]), v: 0, i: 0, n: 0, cx: 0, cy: 0, cz: 0, r: 0, bb: [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity] } : null);
        for (const it of items) { const g = G[it.mat * nSec + it.sec]; g.n++; g.cx += it.t[0]; g.cy += it.t[1]; g.cz += it.t[2]; }
        for (const g of G) if (g) { g.cx /= g.n; g.cy /= g.n; g.cz /= g.n; }
        for (const it of items) { const g = G[it.mat * nSec + it.sec], d = Math.hypot(it.t[0] - g.cx, it.t[1] - g.cy, it.t[2] - g.cz) + it.R; if (d > g.r) g.r = d; }
        for (const it of items) {
          const g = G[it.mat * nSec + it.sec], P = it.part, pp = P.pos, pc = P.col, pn = P.nrm, m = it.m, n = it.n, tx = it.t[0], ty = it.t[1], tz = it.t[2], cr = it.c[0], cg = it.c[1], cb = it.c[2], far = it.far;
          const pos = g.pos, col = g.col, piv = g.piv, nrm = g.nrm, v0 = g.v, N3 = P.nv * 3;
          const m0 = m[0], m1 = m[1], m2 = m[2], m3 = m[3], m4 = m[4], m5 = m[5], m6 = m[6], m7 = m[7], m8 = m[8];
          for (let q = 0, o = v0 * 3, o4 = v0 * 4; q < N3; q += 3, o += 3, o4 += 4) {
            const x = pp[q], y = pp[q + 1], z = pp[q + 2];
            pos[o] = m0 * x + m1 * y + m2 * z + tx; pos[o + 1] = m3 * x + m4 * y + m5 * z + ty; pos[o + 2] = m6 * x + m7 * y + m8 * z + tz;
            col[o] = pc[q] * cr; col[o + 1] = pc[q + 1] * cg; col[o + 2] = pc[q + 2] * cb;
            piv[o4] = tx; piv[o4 + 1] = ty; piv[o4 + 2] = tz; piv[o4 + 3] = far;
          }
          if (nrm) for (let q = 0, o = v0 * 3; q < N3; q += 3, o += 3) {
            const a = pn[q], b = pn[q + 1], c = pn[q + 2], X = n[0] * a + n[1] * b + n[2] * c, Y = n[3] * a + n[4] * b + n[5] * c, Z = n[6] * a + n[7] * b + n[8] * c, L = 1 / (Math.sqrt(X * X + Y * Y + Z * Z) || 1);
            nrm[o] = X * L; nrm[o + 1] = Y * L; nrm[o + 2] = Z * L;
          }
          const id = P.idx, gi = g.idx; for (let q = 0, o = g.i; q < id.length; q++, o++) gi[o] = id[q] + v0;
          g.v += P.nv; g.i += id.length;
          const bb = g.bb, R = it.R;
          if (tx - R < bb[0]) bb[0] = tx - R; if (ty - R < bb[1]) bb[1] = ty - R; if (tz - R < bb[2]) bb[2] = tz - R;
          if (tx + R > bb[3]) bb[3] = tx + R; if (ty + R > bb[4]) bb[4] = ty + R; if (tz + R > bb[5]) bb[5] = tz + R;
        }
        const meshes = []; let tris = 0, verts = 0;
        G.forEach((g, k) => {
          if (!g) return;
          const geo = new THREE.BufferGeometry();
          geo.setAttribute('position', new THREE.BufferAttribute(g.pos, 3)); geo.setAttribute('color', new THREE.BufferAttribute(g.col, 3)); geo.setAttribute('pivot', new THREE.BufferAttribute(g.piv, 4));
          if (g.nrm) geo.setAttribute('normal', new THREE.BufferAttribute(g.nrm, 3));
          geo.setIndex(new THREE.BufferAttribute(g.idx, 1));
          const b = g.bb; geo.boundingBox = new THREE.Box3(new THREE.Vector3(b[0], b[1], b[2]), new THREE.Vector3(b[3], b[4], b[5])); geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(g.cx, g.cy, g.cz), g.r);   // по центроиду: сектор за спиной отсекается
          const mesh = new THREE.Mesh(geo, k < nSec ? materials.flat : materials.smooth); mesh.name = `geokit-${k < nSec ? 'rock' : 'plant'}-${k % nSec}`;
          meshes.push(mesh); tris += g.idx.length / 3; verts += g.v;
        });
        return { meshes, tris, verts, calls: meshes.length };
      },
    };
  }

  const stats = {};
  for (const [k, T] of Object.entries(types)) stats[k] = T.variants.map((v) => v.lod.map((p) => p.nt));
  return { theme, palette: palName, seed, types, materials, pick, batch, lodOf, stats, buildMs: performance.now() - t0, dispose() { materials.flat.dispose(); materials.smooth.dispose(); } };
}
