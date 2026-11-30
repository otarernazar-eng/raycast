// SafeTrip · terrainfx — «игровая» поверхность детального участка рельефа (для walk.js).
// По спецификации research/mangystau_art_spec.md (§1, §2, §4.2): горизонтальные слои, бронирующая плита с бровкой,
// террасы только на уклоне > 30°, LUT-полосы по мировой высоте (1 выборка), без динамических теней (AO/тень запечены).
//
// 1) Геометрия: вложенная сетка 2 м (до 200 м от центра) → 4 м (до 520 м) → 8 м (до края 800 м).
//    Высота = реальный DEM (бикубика по пикселям Terrarium, без выбросов) + детерминированная деталь в метрах:
//    террасы h' = s·(floor(h/s) + smoothstep(.5−k, .5+k, fract(h/s))), s = 2–6 м, k = 0.08–0.15, на уклоне > 30°;
//    бровка плиты (k = 0.03) у верха склона; вертикальные желоба на стенах (вблизи); микрорельеф ±0.3–0.8 м на пологом.
//    Деталь не больше ±3 м и гаснет к 520 м; у края участка её нет (сшивка с макетом как раньше).
//    Все узлы решётки 2 м заполнены так, что triElev по ней даёт ровно нарисованную поверхность
//    (грубые ячейки — линейная интерполяция по их же треугольникам, стыки уровней — «веера» без Т-щелей).
// 2) Запекается в атрибуты: AO/кривизна (6/20/50 м), осыпь, уклон DEM, тень от солнца сцены (марш по карте высот),
//    расстояние до стены (зоны сора).
// 3) Шейдер поверх MeshLambert (туман, logDepth, свет сцены — штатные three.js): LUT слоёв 512×1 (0.5 м/тексель),
//    biplanar-деталь на стенах ближе 45 м, щебень, полигоны сора / влажный ил по расстоянию до стены.

// ---------- геология и палитры по месту (§1, §2; цвета — оценки спецификации) ----------
// cap — мощность бронирующей плиты (м), groove — глубина желобов (м), gw — их шаг (м), chalk — доля LUT на стенах,
// salt — сила эффектов сора, packs — колонка слоёв сверху вниз: t (м), c (цвет или чередование), r — ритм прослоев (м), j — разброс яркости
const GEO = {
  bozzhyra: { cap: 12, groove: 0.5, gw: 7, chalk: 0.85, salt: 0.6, silt: '#8E8578', crust: '#F2EFE8', talus: '#B8A98E', packs: [
    { t: 12, c: '#C9B48E', r: [1, 3], j: 0.06 }, { t: 60, c: '#E6DFD2', r: [0.5, 2], j: 0.05 },
    { t: 45, c: ['#D9B9A3', '#AEB4B4', '#E6DFD2'], r: [0.5, 3], j: 0.04 }, { t: 999, c: ['#CFC3AA', '#D9B9A3', '#B8A98E'], r: [1, 4], j: 0.04 }] },
  tuzbair: { cap: 6, groove: 1.6, gw: 4, chalk: 0.9, salt: 1.0, silt: '#8E8578', crust: '#F6F4EF', talus: '#E2DBCD', packs: [
    { t: 6, c: '#D8C29A', r: [1, 2], j: 0.04 }, { t: 70, c: '#F0ECE3', r: [0.3, 1.5], j: 0.03, streak: '#D8C29A' },
    { t: 20, c: ['#C8ADA0', '#E2DBCD'], r: [0.5, 2], j: 0.03 }, { t: 999, c: ['#E2DBCD', '#C8ADA0'], r: [1, 3], j: 0.03 }] },
  sherkala: { cap: 4, groove: 1.2, gw: 6, chalk: 0.8, salt: 0.3, silt: '#8E8578', crust: '#EEEAE2', talus: '#A8977A', packs: [
    { t: 5, c: '#D2B983', r: [1, 3], j: 0.05 }, { t: 999, c: ['#E3D9C3', '#D2B983', '#E3D9C3', '#A9AC98'], r: [1, 4], j: 0.05 }] },
  torysh: { cap: 3, groove: 0.3, gw: 6, chalk: 0.6, salt: 0.4, silt: '#8E8578', crust: '#E4DFD3', talus: '#A8977A', packs: [
    { t: 999, c: ['#C7AE82', '#B07D5E', '#C7AE82'], r: [1, 4], j: 0.05 }] },
  _: { cap: 10, groove: 0.6, gw: 5, chalk: 0.75, salt: 0.5, silt: '#8E8578', crust: '#EEEAE2', talus: '#B8A98E', packs: [
    { t: 10, c: '#C9B48E', r: [1, 3], j: 0.05 }, { t: 999, c: ['#E3D9C3', '#D9B9A3', '#CFC3AA'], r: [0.5, 3], j: 0.05 }] },
};
export function geoFor(id) { return GEO[id] || GEO._; }

// ---------- хэш и шум (JS) ----------
export function hashI(i) { let h = Math.imul(i | 0, 0x9E3779B1); h ^= h >>> 15; h = Math.imul(h, 0x85EBCA77); h ^= h >>> 13; return (h >>> 0) / 4294967296; }
function h2(i, j) { return hashI(Math.imul(i | 0, 73856093) ^ Math.imul(j | 0, 19349663)); }
function vn2(x, y) {
  const i = Math.floor(x), j = Math.floor(y); let fx = x - i, fy = y - j; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy);
  const a = h2(i, j), b = h2(i + 1, j), c = h2(i, j + 1), d = h2(i + 1, j + 1);
  return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}
function vn1(x) { const i = Math.floor(x); let f = x - i; f = f * f * (3 - 2 * f); const a = hashI(i + 77); return a + (hashI(i + 78) - a) * f; }
function benchU(h) { return h / 6 + 0.4 * vn1(h / 11 + 5.3); }   // номер уровня полки (монотонно по высоте)
function sstep(a, b, x) { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); }

// деталь (м) в точке. x — восток, y — север (м от центра места); h — высота DEM; g, gx, gy — уклон DEM (tan) и его компоненты
// (gx — по востоку, gy — по югу); top — местный верх (макс. DEM в ±48 м); fine — узел в зоне 2 м; geo — параметры места
export function detailAt(x, y, h, g, gx, gy, top, fine, geo) {
  // микрорельеф на пологом: ±0.3–0.8 м (волны 37, 11 и вблизи 4.7 м)
  let micro = (vn2(x / 37, y / 37) - 0.5) * 0.9 + (vn2(x / 11.3 + 17.3, y / 11.3 - 5.1) - 0.5) * 0.45;
  if (fine) micro += (vn2(x / 4.7 + 31.1, y / 4.7 + 7.7) - 0.5) * 0.28;
  const talus = sstep(0.3, 0.5, g) * (1 - sstep(0.62, 0.8, g));    // 17°…38°: бугристее (осыпи)
  micro *= 1 + 0.8 * talus;
  const ws = sstep(0.55, 0.75, g);                                 // 29°…37°: стена — террасы
  if (ws <= 0) return Math.max(-3, Math.min(3, micro));
  // террасы по абсолютной высоте: уровни полок — общая для всего места последовательность (период 4.5–9 м, «шум» по высоте),
  // поэтому полки горизонтальны и не «прыгают» вдоль склона. От уклона зависит только ширина полки b (непрерывно):
  // сетка 2/4 м не разрешит уступ круче подъёма на ячейку, полка ≈ 1 ячейка. Край уступа k = 0.1–0.18.
  const cell = fine ? 2 : 4, u = benchU(h), thk = 0.2 / (benchU(h + 0.1) - benchU(h - 0.1));
  const b = Math.min(0.5, cell * 0.9 * g / thk + 0.15), k = 0.1 + 0.08 * vn2(x / 90 - 1.3, y / 90 + 4.4);
  const fl = Math.floor(u), f = u - fl;
  let terr = thk * (sstep(b, 1 - k * (1 - b), f) - f + b / 2) * (fine ? 1 : 0.6);
  // почти отвесная стена (> ~60°): ступени сетка уже не разрешит — там работают полосы и желоба
  terr *= 1 - 0.75 * sstep(1.5, 2.6, g);
  // бровка бронирующей плиты: в верхних cap м склона — одна резкая ступень (k = 0.03); единственное место, где деталь до ±4.5 м
  const capT = geo.cap, cb = top - capT;
  let cap = 0, wc = 0;
  if (h > cb - 2) { wc = sstep(cb - 2, cb + 1, h); cap = Math.max(-4.5, Math.min(4.5, cb + capT * sstep(0.47, 0.53, (h - cb) / capT) - h)); }
  // вертикальные желоба между рёбрами: шум вдоль горизонтали склона (шаг ≥ 7 м — меньше сетка 2 м не покажет), только в зоне 2 м
  if (fine && geo.groove > 0 && g > 0.01) {
    const tx = -gy / g, ty = gx / g, cc = (x * tx - y * ty) / Math.max(7, geo.gw) + 0.35 * vn1(h / 9), e = 2 * vn1(cc) - 1;
    terr -= geo.groove * e * e * sstep(1.1, 1.6, g);               // e² — плавное дно, ребро помягче (без «пилы»)
  }
  const d = Math.max(-3, Math.min(3, ws * terr + (1 - ws) * micro));
  return wc > 0 ? d * (1 - wc * ws) + cap * wc * ws : d;
}

// ---------- бикубика Catmull-Rom по декодированному DEM, с ограничением по 4 центральным пикселям (без «звона» у обрывов) ----------
export function decodeTerrarium(px, W, H) {
  const E = new Float32Array(W * H);
  for (let k = 0, q = 0; k < E.length; k++, q += 4) E[k] = px[q] * 256 + px[q + 1] + px[q + 2] / 256 - 32768;
  return E;
}
const WU = new Float64Array(4), WV = new Float64Array(4);
function cr(t, w) { const t2 = t * t, t3 = t2 * t; w[0] = -0.5 * t3 + t2 - 0.5 * t; w[1] = 1.5 * t3 - 2.5 * t2 + 1; w[2] = -1.5 * t3 + 2 * t2 + 0.5 * t; w[3] = 0.5 * t3 - 0.5 * t2; }
export function cubicAt(E, W, H, u, v) {
  u = Math.min(Math.max(u, 1), W - 2.001); v = Math.min(Math.max(v, 1), H - 2.001);
  const iu = Math.floor(u), iv = Math.floor(v); cr(u - iu, WU); cr(v - iv, WV);
  let s = 0;
  for (let j = 0; j < 4; j++) { const o = (iv + j - 1) * W + iu; s += WV[j] * (WU[0] * E[o - 1] + WU[1] * E[o] + WU[2] * E[o + 1] + WU[3] * E[o + 2]); }
  const o = iv * W + iu, a = E[o], b = E[o + 1], c = E[o + W], d = E[o + W + 1];
  return Math.min(Math.max(a, b, c, d), Math.max(Math.min(a, b, c, d), s));
}

// ---------- сборка участка ----------
// o: { N, half, ex0, ny0, gmin, sc, E, W, H, colU(I), rowV(J), edgeBase(I, J, dem), geo, sun: [x, y, z] (направление на солнце, мир),
//      yieldFn, stale(), budget (мс на кусок) }
// → { h (N×N, 2 м), pos, nrm, uv, fx, fx2, index, nv, tris, stats } или null, если устарело
export const LOD = { R2: 200, R4: 520 };
export async function buildPatch(o) {
  const { N, half, ex0, ny0, E, W, H, geo } = o, S2 = 2, C = (N - 1) / 4;  // C ячеек 8 м по стороне
  const t00 = performance.now(); let t0 = t00, maxChunk = 0, work = 0; const phase = {};
  let pt = t00, cur = 'lattice', maxAt = ''; const mark = (n) => { const t = performance.now(); phase[n] = Math.round(t - pt); pt = t; cur = 'after ' + n; };
  const tick = async () => {
    const t = performance.now(); if (t - t0 < o.budget) return false;
    if (t - t0 > maxChunk) { maxChunk = t - t0; maxAt = cur; } work += t - t0; await o.yieldFn(); t0 = performance.now(); return o.stale();
  };
  // 1) решётка 8 м: высота (с подмешиванием макета у края), уклон, местный верх, расстояние до стены
  const B = C + 1, Bh = new Float32Array(B * B), Gx = new Float32Array(B * B), Gy = new Float32Array(B * B), Gs = new Float32Array(B * B);
  const U = new Float64Array(N), V = new Float64Array(N);
  for (let I = 0; I < N; I++) U[I] = o.colU(I);
  for (let J = 0; J < N; J++) V[J] = o.rowV(J);
  for (let j = 0; j < B; j++) {
    for (let i = 0; i < B; i++) Bh[j * B + i] = o.edgeBase(4 * i, 4 * j, cubicAt(E, W, H, U[4 * i], V[4 * j]));
    if (await tick()) return null;
  }
  for (let j = 0; j < B; j++) for (let i = 0; i < B; i++) {
    const i0 = Math.max(0, i - 1), i1 = Math.min(B - 1, i + 1), j0 = Math.max(0, j - 1), j1 = Math.min(B - 1, j + 1);
    const dx = (Bh[j * B + i1] - Bh[j * B + i0]) / ((i1 - i0) * 8), dy = (Bh[j1 * B + i] - Bh[j0 * B + i]) / ((j1 - j0) * 8);
    Gx[j * B + i] = dx; Gy[j * B + i] = dy; Gs[j * B + i] = Math.hypot(dx, dy);
  }
  const Top = await maxFilter(Bh, B, 6, tick); if (!Top) return null;    // макс. DEM в ±48 м — уровень бровки
  const Wd = wallDistance(Gs, B, 0.7);                                   // м до ближайшего склона > 35° (в пределах участка)
  mark('lattice'); if (await tick()) return null;
  // 2) уровень каждой ячейки 8 м: шаг в узлах 2 м (1 = 2 м, 2 = 4 м, 4 = 8 м)
  const lev = new Uint8Array(C * C), mid = C / 2;
  for (let cj = 0; cj < C; cj++) for (let ci = 0; ci < C; ci++) {
    const m = Math.max(Math.abs(ci + 0.5 - mid), Math.abs(cj + 0.5 - mid)) * 8;
    lev[cj * C + ci] = m < LOD.R2 ? 1 : m < LOD.R4 ? 2 : 4;
  }
  const levAt = (ci, cj) => (ci < 0 || cj < 0 || ci >= C || cj >= C ? 4 : lev[cj * C + ci]);
  // 3) какие узлы «настоящие» (углы листьев, не лежащие внутри стороны более грубого листа)
  const NN = N * N, real = new Uint8Array(NN), h = new Float32Array(NN);
  for (let cj = 0; cj < C; cj++) {
    for (let ci = 0; ci < C; ci++) {
      const s = lev[cj * C + ci];
      for (let jj = 0; jj <= 4; jj += s) for (let ii = 0; ii <= 4; ii += s) real[(4 * cj + jj) * N + 4 * ci + ii] = 1;
    }
    if ((cj & 31) === 31 && await tick()) return null;
  }
  for (let cj = 0; cj < C; cj++) for (let ci = 0; ci < C; ci++) {
    if (ci === 0 && (cj & 31) === 31 && await tick()) return null;
    const s = lev[cj * C + ci]; if (s === 1) continue;
    for (let jj = 0; jj <= 4; jj += s) for (let ii = 0; ii <= 4; ii += s) {
      const I0 = 4 * ci + ii, J0 = 4 * cj + jj;
      if (ii < 4) for (let q = 1; q < s; q++) real[J0 * N + I0 + q] = 0;
      if (jj < 4) for (let q = 1; q < s; q++) real[(J0 + q) * N + I0] = 0;
    }
  }
  mark('marks'); if (await tick()) return null;
  // 4) высоты настоящих узлов: DEM (бикубика) + деталь
  let nReal = 0;
  const bil = (A, gi, gj) => {
    const i0 = Math.min(B - 2, Math.floor(gi)), j0 = Math.min(B - 2, Math.floor(gj)), fx = gi - i0, fy = gj - j0, k = j0 * B + i0;
    return (A[k] * (1 - fx) + A[k + 1] * fx) * (1 - fy) + (A[k + B] * (1 - fx) + A[k + B + 1] * fx) * fy;
  };
  for (let J = 0; J < N; J++) {
    const ny = ny0 - J * S2, dyc = Math.abs(J * S2 - half);
    for (let I = 0; I < N; I++) {
      const k = J * N + I; if (!real[k]) continue; nReal++;
      const on8 = (I & 3) === 0 && (J & 3) === 0;
      let v = on8 ? Bh[(J >> 2) * B + (I >> 2)] : cubicAt(E, W, H, U[I], V[J]);
      const dist = Math.max(Math.abs(I * S2 - half), dyc), wE = 1 - sstep(LOD.R4 - 130, LOD.R4 - 10, dist);
      if (wE > 0) {
        const gi = I / 4, gj = J / 4;
        v += wE * detailAt(ex0 + I * S2, ny, v, bil(Gs, gi, gj), bil(Gx, gi, gj), bil(Gy, gi, gj), bil(Top, gi, gj), dist < LOD.R2 + 8, geo);
      }
      h[k] = v;
    }
    if (await tick()) return null;
  }
  mark('heights');
  // 5) остальные узлы — интерполяция по треугольникам своего листа (от грубых к мелким)
  const fillLeaf = (I0, J0, s) => {
    const a = h[J0 * N + I0], b = h[J0 * N + I0 + s], c = h[(J0 + s) * N + I0], d = h[(J0 + s) * N + I0 + s], inv = 1 / s;
    for (let jj = 0; jj <= s; jj++) for (let ii = 0; ii <= s; ii++) {
      const k = (J0 + jj) * N + I0 + ii; if (real[k]) continue;
      const x = ii * inv, y = jj * inv;
      h[k] = x + y <= 1 ? a + (b - a) * x + (c - a) * y : d + (c - d) * (1 - x) + (b - d) * (1 - y);
    }
  };
  for (const pass of [4, 2]) for (let cj = 0; cj < C; cj++) {
    for (let ci = 0; ci < C; ci++) {
      if (lev[cj * C + ci] !== pass) continue;
      for (let jj = 0; jj < 4; jj += pass) for (let ii = 0; ii < 4; ii += pass) fillLeaf(4 * ci + ii, 4 * cj + jj, pass);
    }
    if ((cj & 15) === 15 && await tick()) return null;
  }
  mark('fill');
  // 6) треугольники: лист без более мелких соседей — 2 треугольника (a,c,b)+(b,c,d); иначе — веер из центра
  const vid = new Int32Array(NN).fill(-1), list = new Int32Array(NN); let nv = 0;
  const V_ = (k) => { let v = vid[k]; if (v < 0) { v = vid[k] = nv; list[nv++] = k; } return v; };
  let idx = new Uint32Array(300000 * 3), q = 0;
  const tri = (a, b, c) => { if (q + 3 > idx.length) { const n2 = new Uint32Array(idx.length * 2); n2.set(idx); idx = n2; } idx[q++] = a; idx[q++] = b; idx[q++] = c; };
  const poly = [];
  for (let cj = 0; cj < C; cj++) {
    for (let ci = 0; ci < C; ci++) {
      const s = lev[cj * C + ci];
      for (let jj = 0; jj < 4; jj += s) for (let ii = 0; ii < 4; ii += s) {
        const I0 = 4 * ci + ii, J0 = 4 * cj + jj, k = (J, I) => J * N + I;
        const fl = s > 1 && ii === 0 && levAt(ci - 1, cj) < s, fr = s > 1 && ii + s === 4 && levAt(ci + 1, cj) < s;
        const ft = s > 1 && jj === 0 && levAt(ci, cj - 1) < s, fb = s > 1 && jj + s === 4 && levAt(ci, cj + 1) < s;
        const a = V_(k(J0, I0)), b = V_(k(J0, I0 + s)), c = V_(k(J0 + s, I0)), d = V_(k(J0 + s, I0 + s));
        if (!(fl || fr || ft || fb)) { tri(a, c, b); tri(b, c, d); continue; }
        const m = V_(k(J0 + s / 2, I0 + s / 2)), hs = s / 2; poly.length = 0;
        poly.push(a); if (fl) poly.push(V_(k(J0 + hs, I0)));
        poly.push(c); if (fb) poly.push(V_(k(J0 + s, I0 + hs)));
        poly.push(d); if (fr) poly.push(V_(k(J0 + hs, I0 + s)));
        poly.push(b); if (ft) poly.push(V_(k(J0, I0 + hs)));
        for (let t = 0; t < poly.length; t++) tri(m, poly[t], poly[(t + 1) % poly.length]);
      }
    }
    if ((cj & 31) === 31 && await tick()) return null;
  }
  idx = idx.slice(0, q);
  mark('index'); if (await tick()) return null;
  // 7) вершины, нормали (по граням)
  const sc = o.sc, pos = new Float32Array(nv * 3), uv = new Float32Array(nv * 2), nrm = new Float32Array(nv * 3);
  for (let v = 0; v < nv; v++) {
    const k = list[v], J = (k / N) | 0, I = k - J * N;
    pos[v * 3] = (I * S2 - half) * sc; pos[v * 3 + 1] = (h[k] - o.gmin) * sc; pos[v * 3 + 2] = (J * S2 - half) * sc;
    uv[v * 2] = I / (N - 1); uv[v * 2 + 1] = 1 - J / (N - 1);
    if ((v & 0x3fff) === 0x3fff && await tick()) return null;
  }
  for (let t = 0; t < q; t += 3) {
    const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3;
    const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    nrm[a] += nx; nrm[a + 1] += ny; nrm[a + 2] += nz; nrm[b] += nx; nrm[b + 1] += ny; nrm[b + 2] += nz; nrm[c] += nx; nrm[c + 1] += ny; nrm[c + 2] += nz;
    if ((t % 30000) === 0 && await tick()) return null;
  }
  mark('normals');
  // 8) fx = (AO, осыпь, уклон DEM, видимость солнца), fx2 = (расстояние до стены / 1500 м, 0, 0, 0)
  const fx = new Uint8Array(nv * 4), fx2 = new Uint8Array(nv * 4);
  const at = (I, J) => h[Math.min(N - 1, Math.max(0, J)) * N + Math.min(N - 1, Math.max(0, I))];
  const ring = (I, J, r) => (at(I - r, J) + at(I + r, J) + at(I, J - r) + at(I, J + r)) * 0.25;
  const ringD = (I, J, r) => (at(I - r, J - r) + at(I + r, J - r) + at(I - r, J + r) + at(I + r, J + r)) * 0.25;
  const hb = (fi, fj) => { // билинейно по решётке 2 м (fi, fj — дробные индексы)
    const i0 = Math.floor(fi), j0 = Math.floor(fj), x = fi - i0, y = fj - j0, k = j0 * N + i0;
    return (h[k] * (1 - x) + h[k + 1] * x) * (1 - y) + (h[k + N] * (1 - x) + h[k + N + 1] * x) * y;
  };
  const [sx, sy, sz] = o.sun, sh = Math.hypot(sx, sz) || 1, dI = sx / sh / S2, dJ = sz / sh / S2, tanEl = sy / sh;
  for (let v = 0; v < nv; v++) {
    const a = v * 3, L = Math.hypot(nrm[a], nrm[a + 1], nrm[a + 2]) || 1; nrm[a] /= L; nrm[a + 1] /= L; nrm[a + 2] /= L;
    const k = list[v], J = (k / N) | 0, I = k - J * N, h0 = h[k];
    // впадина (+) / выпуклость (−) на 6, 20 и 50 м: впадины темнее (−15…30 %), кромки светлее (+8…15 %)
    const c1 = (ring(I, J, 3) + ringD(I, J, 2)) * 0.5 - h0, c2 = (ring(I, J, 10) + ringD(I, J, 7)) * 0.5 - h0, c3 = ring(I, J, 25) - h0;
    const occ = Math.max(-0.14, Math.min(0.42, c1 * 0.1 + c2 * 0.03 + c3 * 0.006));
    const gi = I / 4, gj = J / 4, g = bil(Gs, Math.min(gi, B - 1.001), Math.min(gj, B - 1.001));
    const talus = sstep(0.3, 0.5, g) * (1 - sstep(0.75, 1.0, g)) * sstep(0.0, 1.5, c2);
    // тень: марш к солнцу по карте высот до 600 м (шаг растёт), мягкий край
    let vis = 1;
    if (sy > 0.02) for (let t = 3; t < 600; t += Math.max(2, t * 0.07)) {
      const fi = I + dI * t, fj = J + dJ * t; if (fi < 0 || fj < 0 || fi >= N - 1 || fj >= N - 1) break;
      const dh = h0 + 0.4 + t * tanEl - hb(fi, fj);                    // > 0 — луч выше земли
      if (dh < 1.5) { vis = Math.min(vis, Math.max(0, dh / 1.5 + 0.0)); if (vis <= 0) break; }
    }
    fx[v * 4] = Math.round(Math.min(1, (1 - occ) / 1.25) * 255); fx[v * 4 + 1] = Math.round(talus * 255);
    fx[v * 4 + 2] = Math.round(Math.min(1, g / 2) * 255); fx[v * 4 + 3] = Math.round(vis * 255);
    fx2[v * 4] = Math.round(Math.min(1, bil(Wd, Math.min(gi, B - 1.001), Math.min(gj, B - 1.001)) / 1500) * 255);
    if ((v & 0x1ff) === 0x1ff && await tick()) return null;
  }
  mark('bake');
  work += performance.now() - t0; maxChunk = Math.max(maxChunk, performance.now() - t0);
  return { h, pos, nrm, uv, fx, fx2, index: idx, nv, tris: q / 3,
    stats: { ms: Math.round(performance.now() - t00), work: Math.round(work), maxChunk: Math.round(maxChunk), maxAt, real: nReal, verts: nv, tris: q / 3, phase } };
}
async function maxFilter(A, B, r, tick) { // разделимый максимум в окне ±r узлов
  const T = new Float32Array(A.length), R = new Float32Array(A.length);
  for (let j = 0; j < B; j++) { for (let i = 0; i < B; i++) { let m = -Infinity; for (let d = Math.max(0, i - r); d <= Math.min(B - 1, i + r); d++) m = Math.max(m, A[j * B + d]); T[j * B + i] = m; } if (await tick()) return null; }
  for (let j = 0; j < B; j++) { for (let i = 0; i < B; i++) { let m = -Infinity; for (let d = Math.max(0, j - r); d <= Math.min(B - 1, j + r); d++) m = Math.max(m, T[d * B + i]); R[j * B + i] = m; } if (await tick()) return null; }
  return R;
}
function wallDistance(Gs, B, thr) { // фаска 3-4 (в шагах 8 м → метры)
  const D = new Float32Array(B * B), INF = 1e9;
  for (let k = 0; k < D.length; k++) D[k] = Gs[k] > thr ? 0 : INF;
  const a = 8, d = 8 * Math.SQRT2;
  for (let j = 0; j < B; j++) for (let i = 0; i < B; i++) {
    let v = D[j * B + i];
    if (i > 0) v = Math.min(v, D[j * B + i - 1] + a);
    if (j > 0) { v = Math.min(v, D[(j - 1) * B + i] + a); if (i > 0) v = Math.min(v, D[(j - 1) * B + i - 1] + d); if (i < B - 1) v = Math.min(v, D[(j - 1) * B + i + 1] + d); }
    D[j * B + i] = v;
  }
  for (let j = B - 1; j >= 0; j--) for (let i = B - 1; i >= 0; i--) {
    let v = D[j * B + i];
    if (i < B - 1) v = Math.min(v, D[j * B + i + 1] + a);
    if (j < B - 1) { v = Math.min(v, D[(j + 1) * B + i] + a); if (i < B - 1) v = Math.min(v, D[(j + 1) * B + i + 1] + d); if (i > 0) v = Math.min(v, D[(j + 1) * B + i - 1] + d); }
    D[j * B + i] = v;
  }
  for (let k = 0; k < D.length; k++) D[k] = Math.min(D[k], 1600);
  return D;
}

// ---------- текстуры ----------
// шум 256² RGBA (тайл): R — пятна, G — зерно/щебень, B — крупные пятна, A — полигоны Вороного (гребни соляной корки)
let NOISE = null;
export function noiseTexture(THREE) {
  if (NOISE) return NOISE;
  const n = 256, d = new Uint8Array(n * n * 4);
  const vp = (x, y, P, seed) => {
    const i = Math.floor(x), j = Math.floor(y); let fx = x - i, fy = y - j; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy);
    const H = (a, b) => h2(((a % P) + P) % P + seed * 1013, ((b % P) + P) % P + seed * 7919);
    const a = H(i, j), b = H(i + 1, j), c = H(i, j + 1), e = H(i + 1, j + 1);
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + e) * fx * fy;
  };
  const CN = 16, pts = [];
  for (let j = 0; j < CN; j++) for (let i = 0; i < CN; i++) pts.push([i + 0.15 + 0.7 * h2(i + 500, j), j + 0.15 + 0.7 * h2(i, j + 900)]);
  const st = (v) => Math.round(sstep(0.12, 0.88, v) * 255);   // мягкий контраст (жёсткое обрезание давало «пятна» с резким краем)
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const u = x / n, v = y / n, o = (y * n + x) * 4;
    d[o] = st(0.65 * vp(u * 8, v * 8, 8, 1) + 0.35 * vp(u * 16, v * 16, 16, 2));
    d[o + 1] = st(0.7 * vp(u * 32, v * 32, 32, 3) + 0.3 * vp(u * 64, v * 64, 64, 4));
    d[o + 2] = st(vp(u * 4, v * 4, 4, 5));
    const px = u * CN, py = v * CN, ci = Math.floor(px), cj = Math.floor(py); let f1 = 9, f2 = 9;
    for (let dj = -1; dj <= 1; dj++) for (let di = -1; di <= 1; di++) {
      const ii = ci + di, jj = cj + dj, p = pts[((jj + CN) % CN) * CN + ((ii + CN) % CN)];
      const qx = p[0] + (ii - ((ii + CN) % CN)), qy = p[1] + (jj - ((jj + CN) % CN)), dd = Math.hypot(px - qx, py - qy);
      if (dd < f1) { f2 = f1; f1 = dd; } else if (dd < f2) f2 = dd;
    }
    d[o + 3] = Math.round(Math.min(1, (f2 - f1) * 1.6) * 255);
  }
  const t = new THREE.DataTexture(d, n, n, THREE.RGBAFormat);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true; t.anisotropy = 4; t.needsUpdate = true;
  return (NOISE = t);
}
// LUT слоёв 512×1, 0.5 м на тексель: от top − 236 м (низ) до top + 20 м; mip-уровни сами гасят полосы вдали
export const LUT = { n: 512, m: 0.5, above: 20 };
const lutCache = new Map();
export function strataTexture(THREE, id) {
  const key = GEO[id] ? id : '_'; if (lutCache.has(key)) return lutCache.get(key);
  const geo = GEO[key], n = LUT.n, d = new Uint8Array(n * 4), rgb = (hx) => [1, 3, 5].map((i) => parseInt(hx.slice(i, i + 2), 16));
  const put = (i, c, k) => { // k — множитель яркости; альбедо ≤ 0.85 (§2), иначе мел «выгорает» в VR
    const l = (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) / 255 * k, s = l > 0.85 ? 0.85 / l : 1;
    for (let ch = 0; ch < 3; ch++) d[i * 4 + ch] = Math.max(0, Math.min(255, Math.round(c[ch] * k * s)));
    d[i * 4 + 3] = 255;
  };
  let i = n - 1 - Math.round(LUT.above / LUT.m), seed = 11;
  for (let k = n - 1; k > i; k--) put(k, rgb(geo.packs[0].c.length ? (Array.isArray(geo.packs[0].c) ? geo.packs[0].c[0] : geo.packs[0].c) : '#C9B48E'), 1);
  for (const p of geo.packs) {
    const end = Math.max(-1, i - Math.round(p.t / LUT.m)), cols = Array.isArray(p.c) ? p.c : [p.c]; let ci = 0, first = true;
    while (i > end) {
      const th = p.r[0] + (p.r[1] - p.r[0]) * hashI(seed++), nT = Math.max(1, Math.round(th / LUT.m));
      let col = rgb(cols[ci % cols.length]); ci += cols.length > 1 && hashI(seed++) < 0.7 ? 1 : 0;
      if (p.streak && hashI(seed++) < 0.1) col = rgb(p.streak);
      const k0 = 1 + (hashI(seed++) - 0.5) * 2 * p.j;
      for (let t = 0; t < nT && i > end; t++, i--) {
        const base = t === nT - 1 && nT >= 2 ? 0.9 : 1;                 // тонкая тёмная линия у подошвы прослоя
        put(i, col, k0 * base * (first && t < 2 ? 0.85 : 1));            // граница пачки — темнее (ниша/карниз)
      }
      first = false;
    }
    if (i < 0) break;
  }
  const t = new THREE.DataTexture(d, n, 1, THREE.RGBAFormat);
  t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.needsUpdate = true;
  lutCache.set(key, t); return t;
}
// общие юниформы шейдеров участка и грубого рельефа для места
export function fxUniforms(THREE, id, top) {
  const geo = geoFor(id), lin = (hx) => new THREE.Color(hx);   // Color(hex) в three — уже линейный (ColorManagement)
  return {
    uNoise: { value: noiseTexture(THREE) }, uStrata: { value: strataTexture(THREE, id) },
    uLut: { value: new THREE.Vector2(top + LUT.above - LUT.n * LUT.m, 1 / (LUT.n * LUT.m)) },
    uGeo: { value: new THREE.Vector4(geo.chalk, geo.salt, 0, 0) },
    uSilt: { value: lin(geo.silt) }, uCrust: { value: lin(geo.crust) }, uTalus: { value: lin(geo.talus) },
  };
}

// ---------- материал участка ----------
const SUNVIS = (THREE) => THREE.ShaderChunk.lights_fragment_begin
  .replace('getDirectionalLightInfo( directionalLight, directLight );', 'getDirectionalLightInfo( directionalLight, directLight ); directLight.color *= vFx.w;')
  .replace('getSunLightInfo( sunLight, directLight );', 'getSunLightInfo( sunLight, directLight ); directLight.color *= vFx.w;');
// u: fxUniforms(...) + { uOff: Vector3(east, gmin, −north) участка, uInvSc }
export function patchMaterial(THREE, m, u) {
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, u);
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', `#include <common>
attribute vec4 fx; attribute vec4 fx2; varying vec4 vFx; varying float vWd; varying vec3 vAbs; varying vec3 vWN; uniform vec3 uOff; uniform float uInvSc;`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
vAbs = position * uInvSc + uOff; vWN = normal; vFx = fx; vWd = fx2.x;`);
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', `#include <common>
varying vec4 vFx; varying float vWd; varying vec3 vAbs; varying vec3 vWN;
uniform sampler2D uNoise, uStrata; uniform vec2 uLut; uniform vec4 uGeo; uniform vec3 uSilt, uCrust, uTalus;`)
      .replace('#include <lights_fragment_begin>', SUNVIS(THREE))
      .replace('#include <map_fragment>', `#include <map_fragment>
{
  vec3 col = diffuseColor.rgb, n = normalize(vWN);
  float d = length(vViewPosition);
  float wall = max(smoothstep(0.88, 0.6, n.y), smoothstep(0.35, 0.8, vFx.z) * 0.85);   // 28°…53° по сетке или крутой DEM
  float aoF = vFx.x * 1.25, tal = vFx.y;
  vec4 M = texture2D(uNoise, vAbs.xz * (1.0 / 260.0));                                  // пятна 30–60 м (+ коробление слоёв)
  // слои: одна выборка LUT по мировой высоте, коробление ±1.5 м на ~65 м
  vec3 lut = texture2D(uStrata, vec2((vAbs.y + (M.b - 0.5) * 3.0 - uLut.x) * uLut.y, 0.5)).rgb;
  col = mix(col, lut, wall * uGeo.x);
  col = mix(col, uTalus, tal * 0.45);                                                   // осыпь: щебень темнее стены
  float kk = 1.0 + ((M.r - 0.5) * 0.2 + (M.g - 0.5) * 0.12) * (1.0 - smoothstep(500.0, 1500.0, d));
  float flat_ = 1.0 - wall;
  float lum = dot(col, vec3(0.3, 0.59, 0.11)), chroma = max(col.r, max(col.g, col.b)) - min(col.r, min(col.g, col.b));
  float salty = smoothstep(0.38, 0.52, lum) * (1.0 - smoothstep(0.05, 0.12, chroma)) * flat_ * uGeo.y;
  float wet = (1.0 - smoothstep(0.17, 0.23, vWd)) * smoothstep(0.45, 0.6, M.g);        // ил у стены (0–300 м), пятнами
  col = mix(col, uSilt, salty * wet * 0.75);
  if (d < 45.0) {                                                                       // деталь только вблизи (30→45 м)
    float near = 1.0 - smoothstep(30.0, 45.0, d);
    vec2 uF = vAbs.xz * 0.05, uX = vec2(vAbs.z, vAbs.y * 3.0) * 0.05, uZ = vec2(vAbs.x, vAbs.y * 3.0) * 0.05;
    vec2 dF = dFdx(uF), eF = dFdy(uF), dX = dFdx(uX), eX = dFdy(uX), dZ = dFdx(uZ), eZ = dFdy(uZ);
    vec4 F = vec4(0.5), Wt = vec4(0.5); float pb = 0.5;
    if (wall < 0.98) { F = textureGrad(uNoise, uF, dF, eF); pb = textureGrad(uNoise, uF * 6.0, dF * 6.0, eF * 6.0).g; }  // + щебень ~10 см
    if (wall > 0.02) {                                                                  // biplanar: стены почти всегда вертикальны
      vec2 an = abs(n.xz) + 0.001; an /= an.x + an.y;
      Wt = textureGrad(uNoise, uX, dX, eX) * an.x + textureGrad(uNoise, uZ, dZ, eZ) * an.y;
    }
    vec4 T = mix(F, Wt, wall);
    kk *= 1.0 + ((T.r - 0.5) * (0.3 + 0.3 * tal) + (T.g - 0.5) * 0.26) * near;
    kk *= 1.0 - 0.3 * (pb - 0.5) * flat_ * (1.0 - salty) * (1.0 - smoothstep(6.0, 20.0, d));  // мелкое зерно щебня (без порога: порог давал «пятна»)
    float dry = smoothstep(0.17, 0.23, vWd);                                            // сухая корка 300–1500 м от стены
    float ridge = (1.0 - smoothstep(0.03, 0.1, F.a)) * salty * dry * near;               // гребни соляных полигонов 0.8–2.5 м
    col = mix(col, uCrust, ridge * 0.8); kk *= 1.0 - 0.05 * salty * dry * near * smoothstep(0.1, 0.4, F.a);
  }
  aoF = clamp(aoF, 0.0, 1.25);
  col *= mix(vec3(1.0), vec3(0.9, 0.94, 1.0), clamp((1.0 - aoF) * 2.5, 0.0, 1.0));     // впадины — с холодным тинтом
  diffuseColor.rgb = col * kk * aoF;
}`);
  };
  m.userData.fx = u;
  m.customProgramCacheKey = () => 'walkFx2';
  return m;
}

// ---------- грубый рельеф вокруг участка (только «на месте»): те же слои LUT на крутых склонах, 1 выборка ----------
export const COARSE_GLSL = {
  vDecl: 'varying vec3 vFxAbs; varying vec3 vFxN; uniform vec4 uFxC;',
  vBody: 'vFxAbs = position * uFxC.x + vec3(0.0, uFxC.y, 0.0); vFxN = normal;',
  fDecl: 'varying vec3 vFxAbs; varying vec3 vFxN; uniform vec4 uFxC; uniform sampler2D uStrata; uniform vec2 uLut; uniform vec4 uGeo;',
  fBody: `if (uFxC.z > 0.5) {
  float wall = smoothstep(0.95, 0.72, normalize(vFxN).y);
  if (wall > 0.01) { vec3 lut = texture2D(uStrata, vec2((vFxAbs.y - uLut.x) * uLut.y, 0.5)).rgb; diffuseColor.rgb = mix(diffuseColor.rgb, lut, wall * uGeo.x); }
}`,
};
