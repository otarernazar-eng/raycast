// SafeTrip · «прогулка» по рельефу в натуральную величину.
// 1) Детальный участок рельефа под ногами: ~1.6×1.6 км, шаг ~8 м, высоты из полной мозаики DEM места,
//    текстура — вырезка из спутника/гипсометрии места + «зерно» и чёткие дороги. Перестраивается, когда отошли >450 м.
// 2) Телепорт лучом правого контроллера (как в Quest): кольцо на земле, курок — переход с затемнением.
// 3) На ПК: двойной клик по земле — переход туда.
// Подключение из app.js: const walk = initWalk({...}); walk.update(dt) в цикле, walk.onStand()/onExit(),
// walk.elevAt(lon, lat) в groundAt, walk.teleportRay(raycaster) по курку / dblclick.
import { makeGeoKit } from './geokit.js';
import { buildPatch, decodeTerrarium, geoFor, fxUniforms, patchMaterial, COARSE_GLSL, LOD } from './terrainfx.js';

export function initWalk(ctx) {
  const { THREE, S, G, scene, rig, camera, renderer, nav } = ctx;
  // step — шаг самой мелкой решётки (2 м у ног, дальше 4 и 8 м — см. terrainfx.js); snap — привязка центра участка к сетке 8 м
  // rebuild — перестройка, когда отошли на 130 м (зона 2 м — 200 м от центра); в полёте выше 30 м — на 450 м
  const P = { half: 800, step: 2, snap: 8, rebuild: 130, rebuildHigh: 450, blend: 120, tex: 1024, texHi: 2048, skirt: 40, maxTp: 300, budget: 5 };
  const N = Math.round(2 * P.half / P.step) + 1;          // 801 × 801 узлов высоты (вершин меша — ~125k, сетка вложенная)
  const st = { area: null, dem: null, demP: null, patch: null, gen: 0, busy: false, noise: null, want: null };
  const clip = { value: new THREE.Vector4(1, 0, -1, 0) };  // прямоугольник, где грубый рельеф не рисуем (x0, z0, x1, z1); x0 > x1 — выкл.
  const idle = () => new Promise((ok) => setTimeout(ok, 0));

  // ---------- рельеф: полная мозаика DEM (декодируется один раз на место) ----------
  function demOf(A) {
    if (st.area !== A) { dropPatch(); st.area = A; st.dem = null; st.demP = null; }
    st.demP ??= (async () => {
      const L = A.meta.dem, { cv, cx } = await ctx.mosaic(A.base, L);
      st.dem = { L, W: cv.width, H: cv.height, px: cx.getImageData(0, 0, cv.width, cv.height).data };
      st.dem.E = decodeTerrarium(st.dem.px, st.dem.W, st.dem.H);      // для бикубики участка
      return st.dem;
    })();
    return st.demP;
  }
  function demElev(D, lon, lat) { // билинейно по пикселям Terrarium: R*256 + G + B/256 − 32768
    const z = D.L.zoom, W = D.W, H = D.H, px = D.px;
    let u = (ctx.lon2tx(lon, z) - D.L.x_range[0]) * 256 - 0.5, v = (ctx.lat2ty(lat, z) - D.L.y_range[0]) * 256 - 0.5;
    u = Math.min(Math.max(u, 0), W - 1.001); v = Math.min(Math.max(v, 0), H - 1.001);
    const iu = Math.floor(u), iv = Math.floor(v), fu = u - iu, fv = v - iv;
    const e = (a, b) => { const k = (b * W + a) * 4; return px[k] * 256 + px[k + 1] + px[k + 2] / 256 - 32768; };
    return (e(iu, iv) * (1 - fu) + e(iu + 1, iv) * fu) * (1 - fv) + (e(iu, iv + 1) * (1 - fu) + e(iu + 1, iv + 1) * fu) * fv;
  }
  // высота по треугольникам сетки (a,c,b)+(b,c,d) — ровно та поверхность, что нарисована
  function triElev(E, W, Hh, fu, fv) {
    fu = Math.min(Math.max(fu, 0), 1) * (W - 1.000001); fv = Math.min(Math.max(fv, 0), 1) * (Hh - 1.000001);
    const i = Math.floor(fu), j = Math.floor(fv), x = fu - i, y = fv - j, a = E[j * W + i], b = E[j * W + i + 1], c = E[(j + 1) * W + i], d = E[(j + 1) * W + i + 1];
    return x + y <= 1 ? a + (b - a) * x + (c - a) * y : d + (c - d) * (1 - x) + (b - d) * (1 - y);
  }
  function coarseElev(lon, lat) { // высота грубой сетки макета (как её рисует buildTerrain)
    const g = G(), [w, , e] = g.bbox;
    return triElev(g.elev, g.gw, g.gh, (lon - w) / (e - w), (ctx.lat2ty(lat, g.z) - g.ty0) / (g.ty1 - g.ty0));
  }
  // высота детального участка (м над уровнем моря) или null, если точка вне него
  function elevAt(lon, lat) {
    const p = st.patch; if (!p || st.area !== S.area) return null;
    const g = G(), ex = (lon - g.lon0) * g.mPerLon - p.ex0, ny = p.ny0 - (lat - g.lat0) * g.mPerLat;
    if (ex < 0 || ny < 0 || ex > 2 * P.half || ny > 2 * P.half) return null;
    return triElev(p.h, N, N, ex / (2 * P.half), ny / (2 * P.half));
  }

  // ---------- текстура участка ----------
  function noiseCanvas() { // «зерно» грунта: мелкий шум + пятна ~6 м; одно на всё приложение
    if (st.noise) return st.noise;
    const n = P.tex, cv = document.createElement('canvas'); cv.width = cv.height = n; const cx = cv.getContext('2d');
    const sm = document.createElement('canvas'); sm.width = sm.height = n / 4; const sx = sm.getContext('2d'), si = sx.createImageData(n / 4, n / 4);
    for (let k = 0; k < si.data.length; k += 4) { const v = 128 + (Math.random() - 0.5) * 70; si.data[k] = si.data[k + 1] = si.data[k + 2] = v; si.data[k + 3] = 255; }
    sx.putImageData(si, 0, 0);
    const im = cx.createImageData(n, n);
    for (let k = 0; k < im.data.length; k += 4) { const v = 128 + (Math.random() - 0.5) * 60; im.data[k] = im.data[k + 1] = im.data[k + 2] = v; im.data[k + 3] = 255; }
    cx.putImageData(im, 0, 0); cx.globalAlpha = 0.6; cx.imageSmoothingEnabled = true; cx.drawImage(sm, 0, 0, n, n); cx.globalAlpha = 1;
    return (st.noise = cv);
  }
  // чёткие снимки вблизи (tools/fetch_hires.py → meta.sat_hi, ~0.9 м/пикс.): тайлы, пересекающие участок
  const hiCache = new Map();
  const hiImg = (src) => { if (!hiCache.has(src)) { if (hiCache.size > 600) hiCache.delete(hiCache.keys().next().value);
    hiCache.set(src, new Promise((ok) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => ok(null); im.src = src; })); } return hiCache.get(src); };
  const hiOverlaps = (H, bb) => { const b = H?.bbox; return !!b && b[0] < bb[2] && b[2] > bb[0] && b[1] < bb[3] && b[3] > bb[1]; };
  async function drawHi(A, bb, cx, n) {
    const H = A.meta?.sat_hi, z = H.zoom, Z = 2 ** z;
    const tx0 = Math.max(H.x_range[0], Math.floor(ctx.lon2tx(bb[0], z))), tx1 = Math.min(H.x_range[1], Math.floor(ctx.lon2tx(bb[2], z)));
    const ty0 = Math.max(H.y_range[0], Math.floor(ctx.lat2ty(bb[3], z))), ty1 = Math.min(H.y_range[1], Math.floor(ctx.lat2ty(bb[1], z)));
    const lonOf = (x) => x / Z * 360 - 180, latOf = (y) => 180 / Math.PI * Math.atan(Math.sinh(Math.PI - 2 * Math.PI * y / Z));
    const X = (lon) => (lon - bb[0]) / (bb[2] - bb[0]) * n, Y = (lat) => (bb[3] - lat) / (bb[3] - bb[1]) * n;
    const jobs = [];
    for (let x = tx0; x <= tx1; x++) for (let y = ty0; y <= ty1; y++)
      jobs.push(hiImg(`${A.base}/${H.path}/${z}/${x}/${y}.${H.ext || 'jpg'}`).then((im) => ({ im, x, y })));
    let ok = 0;
    for (const { im, x, y } of await Promise.all(jobs)) {
      if (!im) continue; ok++;
      const x0 = X(lonOf(x)), x1 = X(lonOf(x + 1)), y0 = Y(latOf(y)), y1 = Y(latOf(y + 1));
      cx.drawImage(im, x0, y0, x1 - x0 + 0.6, y1 - y0 + 0.6);   // +0.6 пикс.: без волосяных щелей между тайлами
    }
    return ok;
  }
  async function patchTexture(A, bb) { // bb = [w, s, e, n] участка
    const hi = hiOverlaps(A.meta?.sat_hi, bb);
    const g = G(), n = hi ? P.texHi : P.tex, cv = document.createElement('canvas'); cv.width = cv.height = n; const cx = cv.getContext('2d');
    const src = A.tex?.image, [w, , e] = g.bbox;
    if (src) { // та же картинка, что у макета (спутник в родном разрешении или гипсометрия + слои), — шва по цвету нет
      const TW = src.width, TH = src.height, ty = (lat) => (ctx.lat2ty(lat, g.z) - g.ty0) / (g.ty1 - g.ty0);
      const sx0 = (bb[0] - w) / (e - w) * TW, sx1 = (bb[2] - w) / (e - w) * TW, sy0 = ty(bb[3]) * TH, sy1 = ty(bb[1]) * TH;
      cx.imageSmoothingEnabled = true; cx.imageSmoothingQuality = 'high';
      cx.drawImage(src, sx0, sy0, sx1 - sx0, sy1 - sy0, 0, 0, n, n);
    } else { cx.fillStyle = '#c4aa80'; cx.fillRect(0, 0, n, n); }
    const sharp = hi ? await drawHi(A, bb, cx, n) : 0;   // поверх обзорной подложки; где чётких тайлов нет — остаётся она
    cx.globalCompositeOperation = 'soft-light'; cx.globalAlpha = sharp ? 0.18 : 0.55; cx.drawImage(noiseCanvas(), 0, 0, n, n); // зерно вблизи (на чётком снимке — едва)
    cx.globalCompositeOperation = 'source-over'; cx.globalAlpha = 1;
    // дороги и обрывы заново, чётко (на макете они размыты до пикселя спутника ~7 м)
    const pxPerM = n / (2 * P.half), X = (lon) => (lon - bb[0]) / (bb[2] - bb[0]) * n, Y = (lat) => (bb[3] - lat) / (bb[3] - bb[1]) * n;
    const trace = (cs) => cs.forEach((c, k) => (k ? cx.lineTo(X(c[0]), Y(c[1])) : cx.moveTo(X(c[0]), Y(c[1]))));
    cx.lineJoin = 'round'; cx.lineCap = 'round';
    for (const r of ctx.linesOf(A.layers?.roads)) {
      if (!ctx.CAR_HW.test(r.p.highway || '')) continue;
      const paved = /^(primary|secondary|trunk|tertiary)/.test(r.p.highway) && !/unpaved|ground|dirt|sand|gravel/.test(r.p.surface || '');
      cx.beginPath(); trace(r.cs); cx.strokeStyle = paved ? 'rgba(90,80,64,.28)' : 'rgba(120,96,60,.3)'; cx.lineWidth = (paved ? 14 : 9) * pxPerM; cx.stroke();   // обочина, пыль
      if (paved) { cx.beginPath(); trace(r.cs); cx.strokeStyle = 'rgba(52,50,48,.92)'; cx.lineWidth = 7.5 * pxPerM; cx.stroke(); }                       // асфальт
      else {                                                                                                                                           // грунтовка: светлое полотно и две колеи
        cx.beginPath(); trace(r.cs); cx.strokeStyle = 'rgba(214,190,150,.7)'; cx.lineWidth = 5.5 * pxPerM; cx.stroke();
        cx.beginPath(); trace(r.cs); cx.strokeStyle = 'rgba(120,94,62,.5)'; cx.lineWidth = 1.2 * pxPerM; cx.setLineDash([]); cx.stroke();
      }
    }
    for (const c of ctx.linesOf(A.layers?.cliffs)) { cx.beginPath(); trace(c.cs); cx.strokeStyle = '#e0402f'; cx.lineWidth = 4 * pxPerM; cx.stroke(); }
    const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
    return tex;
  }

  // ---------- «игровая» поверхность: материал и общие юниформы места (terrainfx.js) ----------
  // уровень «верха колонки слоёв» — 92-й процентиль высот макета места (почти всегда — плато); постоянен для места
  function fxFor(A) {
    if (st.fxA === A) return st.fxU;
    const e = Float32Array.from(G().elev).sort(), top = e[Math.floor(e.length * 0.92)];
    st.fxA = A; st.fxU = fxUniforms(THREE, A.meta?.id, top); st.fxTop = top;
    coarseU.uStrata.value = st.fxU.uStrata.value; coarseU.uLut.value.copy(st.fxU.uLut.value); coarseU.uGeo.value.copy(st.fxU.uGeo.value);
    return st.fxU;
  }
  const coarseU = { uFxC: { value: new THREE.Vector4() }, uStrata: { value: null }, uLut: { value: new THREE.Vector2() }, uGeo: { value: new THREE.Vector4() } };
  function sunDir() { // направление на солнце сцены (в режиме «на месте» его ставит app.js setLight)
    let d = null; scene.traverse((o) => { if (!d && o.isDirectionalLight) d = o.position.clone().sub(o.target.position).normalize(); });
    return d ? [d.x, d.y, d.z] : [0.6, 0.6, 0.5];
  }
  function detailed(m, sc, c, A) {
    const u = { ...fxFor(A), uOff: { value: new THREE.Vector3(c.ex, G().min, -c.ny) }, uInvSc: { value: 1 / sc } };
    return patchMaterial(THREE, m, u);
  }

  // ---------- сборка участка ----------
  function centerFor(lon, lat) { // центр участка: привязан к сетке 8 м (без «дрожи» при перестройке) и не выходит за bbox места
    const g = G(), [w, s, e, n] = g.bbox, q = (v) => Math.round(v / P.snap) * P.snap;
    const clampM = (v, a, b) => (b - a > 2 * P.half ? Math.min(Math.max(v, a + P.half), b - P.half) : (a + b) / 2);
    const ex = clampM(q((lon - g.lon0) * g.mPerLon), (w - g.lon0) * g.mPerLon, (e - g.lon0) * g.mPerLon);
    const ny = clampM(q((lat - g.lat0) * g.mPerLat), (s - g.lat0) * g.mPerLat, (n - g.lat0) * g.mPerLat);
    return { ex, ny };
  }
  async function build(lon, lat) {
    const A = S.area, my = ++st.gen, tb = performance.now(); st.busy = true;
    try {
      const D = await demOf(A); if (my !== st.gen || !S.stand || S.area !== A) return;
      const g = G(), c = centerFor(lon, lat), ex0 = c.ex - P.half, ny0 = c.ny + P.half; // ny0 — северный край
      const L = (ex) => g.lon0 + ex / g.mPerLon, B = (ny) => g.lat0 + ny / g.mPerLat;
      const z = D.L.zoom, X0 = D.L.x_range[0], Y0 = D.L.y_range[0];
      const out = await buildPatch({
        N, half: P.half, ex0, ny0, gmin: g.min, sc: g.scale, E: D.E, W: D.W, H: D.H, geo: geoFor(A.meta?.id), sun: sunDir(),
        colU: (I) => (ctx.lon2tx(L(ex0 + I * P.step), z) - X0) * 256 - 0.5,
        rowV: (J) => (ctx.lat2ty(B(ny0 - J * P.step), z) - Y0) * 256 - 0.5,
        edgeBase: (I, J, dem) => {                 // у края — ровно как макет (плавно за P.blend м)
          const edge = Math.min(I, J, N - 1 - I, N - 1 - J) * P.step, t = Math.min(1, edge / P.blend), w = t * t * (3 - 2 * t);
          return w < 1 ? dem * w + coarseElev(L(ex0 + I * P.step), B(ny0 - J * P.step)) * (1 - w) : dem;
        },
        yieldFn: idle, stale: () => my !== st.gen || !S.stand || S.area !== A, budget: P.budget,
      });
      if (!out || my !== st.gen || !S.stand || S.area !== A) return;
      const t1 = performance.now();
      const h = out.h, bb = [L(ex0), B(ny0 - 2 * P.half), L(ex0 + 2 * P.half), B(ny0)];
      const tex = await patchTexture(A, bb); await idle(); if (my !== st.gen || !S.stand) { tex.dispose(); return; }
      const t2 = performance.now();
      // геометрия в локальных координатах world (как toLocal при exag = 1), начало — в центре участка
      const sc = g.scale, geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(out.pos, 3)); geo.setAttribute('normal', new THREE.BufferAttribute(out.nrm, 3));
      geo.setAttribute('uv', new THREE.BufferAttribute(out.uv, 2)); geo.setAttribute('fx', new THREE.BufferAttribute(out.fx, 4, true));
      geo.setAttribute('fx2', new THREE.BufferAttribute(out.fx2, 4, true)); geo.setIndex(new THREE.BufferAttribute(out.index, 1));
      geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0, 0), Math.SQRT2 * P.half * sc * 1.05);
      { let mn = Infinity, mx = -Infinity; for (let k = 1; k < out.pos.length; k += 3) { mn = Math.min(mn, out.pos[k]); mx = Math.max(mx, out.pos[k]); } geo.boundingSphere.center.y = (mn + mx) / 2; geo.boundingSphere.radius = Math.hypot(Math.SQRT2 * P.half * sc, (mx - mn) / 2) * 1.02; }
      // «юбка» по краю вниз на 40 м — закрывает щели на стыке с грубым рельефом (край участка — решётка 8 м)
      const ring = [], s4 = 4;
      for (let i = 0; i < N - 1; i += s4) ring.push([i, 0]);
      for (let j = 0; j < N - 1; j += s4) ring.push([N - 1, j]);
      for (let i = N - 1; i > 0; i -= s4) ring.push([i, N - 1]);
      for (let j = N - 1; j > 0; j -= s4) ring.push([0, j]);
      ring.push([0, 0]);
      const sp = new Float32Array(ring.length * 6), su = new Float32Array(ring.length * 4), sf = new Uint8Array(ring.length * 8), sf2 = new Uint8Array(ring.length * 8), si = [];
      ring.forEach(([i, j], r) => {
        const x = (i * P.step - P.half) * sc, y = (h[j * N + i] - g.min) * sc, zz = (j * P.step - P.half) * sc;
        sp.set([x, y, zz, x, y - P.skirt * sc, zz], r * 6); su.set([i / (N - 1), 1 - j / (N - 1), i / (N - 1), 1 - j / (N - 1)], r * 4);
        sf.set([200, 0, 0, 255, 160, 0, 0, 255], r * 8); sf2.set([255, 0, 0, 0, 255, 0, 0, 0], r * 8);
        if (r) si.push(2 * r - 2, 2 * r - 1, 2 * r, 2 * r, 2 * r - 1, 2 * r + 1);
      });
      const sgeo = new THREE.BufferGeometry();
      sgeo.setAttribute('position', new THREE.BufferAttribute(sp, 3)); sgeo.setAttribute('uv', new THREE.BufferAttribute(su, 2));
      sgeo.setAttribute('fx', new THREE.BufferAttribute(sf, 4, true)); sgeo.setAttribute('fx2', new THREE.BufferAttribute(sf2, 4, true));
      sgeo.setIndex(si); sgeo.computeVertexNormals();
      const mat = detailed(new THREE.MeshLambertMaterial({ map: tex }), sc, c, A);
      const mesh = new THREE.Mesh(geo, mat), skirt = new THREE.Mesh(sgeo, detailed(new THREE.MeshLambertMaterial({ map: tex, side: THREE.DoubleSide }), sc, c, A));
      mesh.name = 'walkPatch'; skirt.name = 'walkSkirt';
      const grp = new THREE.Group(); grp.add(mesh, skirt);
      grp.position.set(c.ex * sc, 0, -c.ny * sc);
      // замена старого участка — разом, без кадра «без земли»
      dropPatch(true);
      ctx.world.add(grp);
      const stats = { ...out.stats, tex: Math.round(t2 - t1), mesh: Math.round(performance.now() - t2) };
      st.patch = { grp, mesh, h, ex0, ny0, ex: c.ex, ny: c.ny, lon: L(c.ex), lat: B(c.ny), bb, tex, stats };
      const e = 0.5 * sc; // грубый рельеф прячем строго внутри участка (−0.5 м), на стыке — юбка
      clip.value.set((ex0) * sc + e, (-ny0) * sc + e, (ex0 + 2 * P.half) * sc - e, (-(ny0 - 2 * P.half)) * sc - e);
      hookCoarse();
      scatter();
      ctx.moveStand(0, 0, 0, 0);   // встать на новую (точную) землю
      stats.total = Math.round(performance.now() - tb);
    } finally { if (my === st.gen) st.busy = false; }
  }
  // ---------- массовка (geokit.js): глыбы, плиты, осыпи, щебень, конкреции, саксаул, кустарнички, подушки, галофиты ----------
  // Детерминированно по ячейкам в абсолютных метрах (россыпь не «прыгает» при перестройке): крупный слой — ячейки 12 м до 300 м,
  // мелкий — ячейки 4 м до ~105 м, «у ног» — ячейки 3 м до ~55 м (щебень). Что ставить — kit.pick(): уклон, наибольший уклон в ~30 м, кривизна (подножие/бровка),
  // пиксель спутника, сор и его кромка, тема места. Это «массовка» для масштаба и глубины, а не карта растительности.
  // Всё сливается в меши: камни — 8 секторов + ближняя группа (≤ 50 м), растения (≤ 120 м) — 4 сектора + ближняя = ≤ 14 draw calls;
  // секторы за спиной и сбоку отсекает frustum culling (сфера по центроиду сектора).
  const SC = { R: 300, cell: 12, k: 3, Rs: 80, cellS: 4, Rn: 30, cellN: 3, rebuild: 25, sectors: 8, sectorsPlant: 4, nearR: 50, maxAlt: 140 };
  const kits = {};
  let Q = 1, qWant = 1, qAt = 0;   // качество 0.4…1: множитель дальности массовки (адаптивная «прогрузка видимости», см. app.js)
  const setQuality = (q) => { qWant = Math.max(0.4, Math.min(1, q)); };
  function hash2(a, b) { let h = Math.imul(a | 0, 374761393) ^ Math.imul(b | 0, 668265263); h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; }
  function themeOf(A) { // тема и палитра места: meta.theme/meta.palette, иначе по id
    const m = A.meta || {}, id = `${m.id || ''} ${m.name_ru || ''}`.toLowerCase();
    if (m.theme) return { theme: m.theme, palette: m.palette };
    if (/torysh|торыш/.test(id)) return { theme: 'concretion', palette: 'torysh' };
    if (/sherkala|шеркала/.test(id)) return { theme: 'sandstone', palette: 'sherkala' };
    if (/tuzbair|тузба/.test(id)) return { theme: 'chalk', palette: 'tuzbair' };
    return { theme: 'chalk', palette: 'bozzhyra' };
  }
  function roadMask(A, bb) {
    const n = 512, cv = document.createElement('canvas'); cv.width = cv.height = n; const cx = cv.getContext('2d', { willReadFrequently: true });
    cx.fillStyle = '#000'; cx.fillRect(0, 0, n, n); cx.strokeStyle = '#fff'; cx.lineCap = cx.lineJoin = 'round'; cx.lineWidth = 12 * n / (2 * P.half);
    for (const r of ctx.linesOf(A.layers?.roads)) {
      if (!ctx.CAR_HW.test(r.p.highway || '')) continue;
      cx.beginPath(); r.cs.forEach((c, k) => { const x = (c[0] - bb[0]) / (bb[2] - bb[0]) * n, y = (bb[3] - c[1]) / (bb[3] - bb[1]) * n; if (k) cx.lineTo(x, y); else cx.moveTo(x, y); }); cx.stroke();
    }
    return cx.getImageData(0, 0, n, n).data;
  }
  // на участок один раз: пиксели текстуры, маска дорог, уклон/градиент, наибольший уклон в ±32 м, кривизна, доля сора вокруг
  function scatterAux(p, A) {
    if (p.aux) return p.aux;
    const TX = 512, dc = document.createElement('canvas'); dc.width = dc.height = TX;      // пиксели спутника: 512² (3 м/пикс.) хватает для правил, читать 1 МБ, а не 4
    const dcx = dc.getContext('2d', { willReadFrequently: true }); dcx.drawImage(p.tex.image, 0, 0, TX, TX);
    const px = dcx.getImageData(0, 0, TX, TX).data, rm = roadMask(A, p.bb), st8 = 8, K = Math.round(st8 / P.step), N = Math.floor((p.h.length ? Math.round(Math.sqrt(p.h.length)) - 1 : 0) / K) + 1;
    const h = new Float32Array(N * N); { const NN = Math.round(Math.sqrt(p.h.length)); for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) h[j * N + i] = p.h[Math.min(NN - 1, j * K) * NN + Math.min(NN - 1, i * K)]; }
    const gx = new Float32Array(N * N), gz = new Float32Array(N * N), s1 = new Float32Array(N * N), s30 = new Float32Array(N * N), cv = new Float32Array(N * N), tmp = new Float32Array(N * N);
    const H = (i, j) => h[Math.min(N - 1, Math.max(0, j)) * N + Math.min(N - 1, Math.max(0, i))];
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const k = j * N + i, a = (H(i + 1, j) - H(i - 1, j)) / (2 * st8), b = (H(i, j + 1) - H(i, j - 1)) / (2 * st8);   // b — вниз по j = на юг
      gx[k] = a; gz[k] = b; s1[k] = Math.hypot(a, b);
      cv[k] = h[k] - (H(i - 4, j) + H(i + 4, j) + H(i, j - 4) + H(i, j + 4) + H(i - 3, j - 3) + H(i + 3, j - 3) + H(i - 3, j + 3) + H(i + 3, j + 3)) / 8;
    }
    const R = 4;   // max-фильтр ±4 ячейки (32 м), раздельно по осям
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) { let m = 0; for (let d = -R; d <= R; d++) { const ii = i + d; if (ii >= 0 && ii < N) m = Math.max(m, s1[j * N + ii]); } tmp[j * N + i] = m; }
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) { let m = 0; for (let d = -R; d <= R; d++) { const jj = j + d; if (jj >= 0 && jj < N) m = Math.max(m, tmp[jj * N + i]); } s30[j * N + i] = m; }
    const SN = 128, f = TX / SN, sal = new Float32Array(SN * SN), sn = new Float32Array(SN * SN);   // сор: доля «белых нейтральных» пикселей, ячейка 12.5 м
    for (let v = 0; v < SN; v++) for (let u = 0; u < SN; u++) {
      let c = 0, n = 0;
      for (let y = 0; y < f; y += 2) for (let x = 0; x < f; x += 2) { const q = ((v * f + y) * TX + u * f + x) * 4, r = px[q], g = px[q + 1], b = px[q + 2]; n++; if ((r + g + b) / 3 > 190 && Math.max(r, g, b) - Math.min(r, g, b) < 40) c++; }
      sal[v * SN + u] = c / n;
    }
    for (let v = 0; v < SN; v++) for (let u = 0; u < SN; u++) { let a = 0, n = 0; for (let dv = -2; dv <= 2; dv++) for (let du = -2; du <= 2; du++) { const uu = u + du, vv = v + dv; if (uu >= 0 && vv >= 0 && uu < SN && vv < SN) { a += sal[vv * SN + uu]; n++; } } sn[v * SN + u] = a / n; }
    return (p.aux = { px, TX, rm, gx, gz, s1, s30, cv, sn, SN, Ns: N, st8 });
  }
  function dropScatter() { const sc = st.scat; if (!sc) return; sc.grp.parent?.remove(sc.grp); sc.grp.traverse((o) => o.geometry?.dispose()); st.scat = null; }   // материалы общие — в наборе
  function scatter() {
    const t0 = performance.now();
    const p = st.patch, A = S.area; if (!p || !A) return; dropScatter();
    const g = G(), sc = g.scale; camera.getWorldPosition(head);
    const [lon, lat] = ctx.sceneToLL(head.x, head.z), hx = (lon - g.lon0) * g.mPerLon - p.ex0, hy = p.ny0 - (lat - g.lat0) * g.mPerLat;   // голова в метрах от западного/северного края
    const th = themeOf(A), key = `${th.theme}/${th.palette}`, kit = (kits[key] ??= makeGeoKit(THREE, { ...th, seed: 7 }));
    const tK = performance.now(), X = scatterAux(p, A), tA = performance.now(), W2 = 2 * P.half, B = kit.batch(), byType = {}, nS = SC.sectors + 1;   // + «ближняя» группа ≤ 50 м
    const R6 = [0, 0, 0, 0, 0, 0], c = { layer: 'big', slope: 0, slope30: 0, curv: 0, aspect: 0, r: 0, g: 0, b: 0, salty: false, saltNear: 0, x: 0, z: 0, rnd: R6 };
    const at = (ex, ny) => triElev(p.h, N, N, ex / W2, ny / W2);
    const layer = (name, cell, R, K, salt) => {
      c.layer = name;
      const c0 = Math.floor((p.ex0 + hx - R) / cell), c1 = Math.floor((p.ex0 + hx + R) / cell), aH = p.ny0 - hy, r0 = Math.floor((aH - R) / cell), r1 = Math.floor((aH + R) / cell);
      for (let cj = r0; cj <= r1; cj++) for (let ci = c0; ci <= c1; ci++) for (let k = 0; k < K; k++) {
        const ax = ci * cell + hash2(ci * 3 + k + salt, cj) * cell, ay = cj * cell + hash2(ci + salt, cj * 3 + k + 77) * cell;   // абсолютные м: восток, север
        const ex = ax - p.ex0, ny = p.ny0 - ay;
        if (ex < 20 || ny < 20 || ex > W2 - 20 || ny > W2 - 20) continue;
        const dx = ex - hx, dy = ny - hy, d2 = dx * dx + dy * dy; if (d2 > R * R) continue;
        const mu = Math.min(511, Math.floor(ex / W2 * 512)), mv = Math.min(511, Math.floor(ny / W2 * 512));
        if (X.rm[(mv * 512 + mu) * 4] > 128) continue;                                          // не на дороге
        const u = Math.min(X.TX - 1, Math.floor(ex / W2 * X.TX)), v = Math.min(X.TX - 1, Math.floor(ny / W2 * X.TX)), q = (v * X.TX + u) * 4;
        const gi = Math.min(X.Ns - 1, Math.round(ex / X.st8)), gj = Math.min(X.Ns - 1, Math.round(ny / X.st8)), gk = gj * X.Ns + gi;
        c.r = X.px[q]; c.g = X.px[q + 1]; c.b = X.px[q + 2];
        c.salty = (c.r + c.g + c.b) / 3 > 190 && Math.max(c.r, c.g, c.b) - Math.min(c.r, c.g, c.b) < 40;
        c.saltNear = X.sn[Math.min(X.SN - 1, Math.floor(ny / W2 * X.SN)) * X.SN + Math.min(X.SN - 1, Math.floor(ex / W2 * X.SN))];
        c.slope = X.s1[gk]; c.slope30 = X.s30[gk]; c.curv = X.cv[gk]; c.aspect = Math.atan2(-X.gz[gk], -X.gx[gk]); c.x = ax; c.z = -ay;
        for (let r = 0; r < 6; r++) R6[r] = hash2(ci * 7 + k * 131 + r * 977 + salt, cj * 11 + r * 31 + 5);
        const pl = kit.pick(c); if (!pl) continue;
        const T = kit.types[pl.type], far = Math.min(T.far, pl.far || Infinity), dd = Math.sqrt(d2);
        if (dd > far * Q + SC.rebuild) continue;                                                      // дальше — не рисуем (с запасом на ходьбу до перестройки)
        const ns = T.mat === 'flat' ? SC.sectors : SC.sectorsPlant, sec = dd < SC.nearR ? SC.sectors : Math.floor((Math.atan2(dy, dx) / (2 * Math.PI) + 0.5) * ns) % ns;
        B.add(pl, kit.lodOf(pl.type, dd), ex - P.half, at(ex, ny) - g.min, ny - P.half, sec);
        byType[pl.type] = (byType[pl.type] || 0) + 1;
      }
    };
    layer('big', SC.cell, SC.R * Q, SC.k, 0);
    layer('small', SC.cellS, SC.Rs * Q + SC.rebuild, 1, 1013);
    layer('near', SC.cellN, SC.Rn * Q + SC.rebuild, 1, 2027);
    const tP = performance.now(), out = B.build(nS), tB = performance.now();
    const grp = new THREE.Group(); grp.name = 'walkScatter';
    for (const m of out.meshes) { m.scale.setScalar(sc); grp.add(m); }
    grp.position.copy(p.grp.position);
    Object.defineProperty(grp, 'visible', { configurable: true, get: () => nav.alt < SC.maxAlt, set() {} });   // «взгляд дрона» — массовку не рисуем
    ctx.world.add(grp);
    const plants = ['saxaul', 'shrub', 'cushion', 'saltwort'].reduce((a, t) => a + (byType[t] || 0), 0), n = B.items.length;
    st.scat = { grp, hx: p.ex0 + hx, hy, n, rocks: n - plants, bushes: plants, tris: out.tris, verts: out.verts, calls: out.calls, byType, theme: key, ms: performance.now() - t0,
      parts: { kit: +(tK - t0).toFixed(1), aux: +(tA - tK).toFixed(1), place: +(tP - tA).toFixed(1), merge: +(tB - tP).toFixed(1) } };
  }
  function dropPatch(keepClip) {
    dropScatter();
    const p = st.patch; if (!p) { if (!keepClip) clip.value.set(1, 0, -1, 0); return; }
    p.grp.parent?.remove(p.grp);
    p.grp.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); p.tex.dispose();
    st.patch = null; if (!keepClip) clip.value.set(1, 0, -1, 0);
  }
  function hookCoarse() { // грубый рельеф: не рисовать пиксели внутри участка (иначе z-fighting; polygonOffset с logDepth не работает)
    const m = ctx.getTerrainMesh()?.material; if (!m || m.userData.walkClip) return;
    m.userData.walkClip = true;
    m.onBeforeCompile = (sh) => {
      sh.uniforms.uWalkClip = clip; Object.assign(sh.uniforms, coarseU);   // + слои LUT на крутых склонах «на месте»
      sh.vertexShader = sh.vertexShader.replace('#include <common>', `#include <common>\nvarying vec2 vWalkXZ;\n${COARSE_GLSL.vDecl}`)
        .replace('#include <begin_vertex>', `#include <begin_vertex>\nvWalkXZ = position.xz;\n${COARSE_GLSL.vBody}`);
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>\nvarying vec2 vWalkXZ;\nuniform vec4 uWalkClip;\n${COARSE_GLSL.fDecl}`)
        .replace('void main() {', 'void main() {\nif (vWalkXZ.x > uWalkClip.x && vWalkXZ.x < uWalkClip.z && vWalkXZ.y > uWalkClip.y && vWalkXZ.y < uWalkClip.w) discard;')
        .replace('#include <map_fragment>', `#include <map_fragment>\n${COARSE_GLSL.fBody}`);
    };
    m.customProgramCacheKey = () => 'walkClip2'; m.needsUpdate = true;
  }

  // ---------- телепорт ----------
  const target = new THREE.Group(); target.visible = false; target.renderOrder = 50;
  const tm = { color: 0x1f6f93, transparent: true, opacity: 0.9, depthTest: false, depthWrite: false, fog: false, side: THREE.DoubleSide };
  const ringM = new THREE.Mesh(new THREE.RingGeometry(0.55, 0.75, 48), new THREE.MeshBasicMaterial(tm));
  const dotM = new THREE.Mesh(new THREE.CircleGeometry(0.12, 24), new THREE.MeshBasicMaterial(tm));
  const edgeM = new THREE.Mesh(new THREE.RingGeometry(0.75, 0.82, 48), new THREE.MeshBasicMaterial({ ...tm, color: 0xffffff })); // светлый кант — виден на песке
  for (const m of [ringM, dotM, edgeM]) { m.rotation.x = -Math.PI / 2; m.renderOrder = 50; target.add(m); }
  scene.add(target);
  const rc = new THREE.Raycaster(), tmpM = new THREE.Matrix4(), head = new THREE.Vector3();
  // точка, где луч касается земли (марш по высотам + уточнение); null — нет земли ближе maxTp по горизонтали
  function rayGround(r) {
    const o = r.origin, d = r.direction, hz = Math.hypot(d.x, d.z);
    const tMax = hz < 1e-4 ? 3000 : Math.min(3000, P.maxTp / hz), dt = 1.5;
    const below = (t) => o.y + d.y * t - ctx.groundAt(o.x + d.x * t, o.z + d.z * t);
    if (below(0) <= 0) return null;
    for (let t = dt, prev = 0; t <= tMax + dt; prev = t, t += dt) {
      const tt = Math.min(t, tMax);
      if (below(tt) <= 0) {
        let a = prev, b = tt; for (let k = 0; k < 10; k++) { const m = (a + b) / 2; if (below(m) <= 0) b = m; else a = m; }
        const x = o.x + d.x * b, z = o.z + d.z * b; return { point: new THREE.Vector3(x, ctx.groundAt(x, z), z), dist: b };
      }
      if (tt >= tMax) break;
    }
    return null;
  }
  function blocked(r) { // меню и метки важнее телепорта
    rc.ray.copy(r); rc.camera = camera;   // спрайтам-подписям нужна камера
    if (ctx.hud.visible && rc.intersectObject(ctx.menuMesh, false).length) return true;
    return rc.intersectObjects(ctx.pickables, false).length > 0;
  }
  function jumpTo(p) {
    camera.getWorldPosition(head);
    rig.position.x += p.x - head.x; rig.position.z += p.z - head.z; nav.alt = 0;
    ctx.moveStand(0, 0, 0, 0);       // прилипнуть к земле (на ПК — глаза 1.7 м)
  }
  // уклон в точке (tan) по той же земле, по которой ходим: разности на ±1.5 м
  function slopeAt(p) {
    const k = 1.5, gx = ctx.groundAt(p.x + k, p.z) - ctx.groundAt(p.x - k, p.z), gz = ctx.groundAt(p.x, p.z + k) - ctx.groundAt(p.x, p.z - k);
    return Math.hypot(gx, gz) / (2 * k);
  }
  const MAX_TP_SLOPE = 1;   // > 100 % (45°) — обрыв, туда не переносим
  // курок / двойной клик: true — переход выполнен
  function teleportRay(raycaster) {
    if (!S.stand) return false;
    const r = raycaster.ray.clone(); if (blocked(r)) return false;
    const hit = rayGround(r); if (!hit || slopeAt(hit.point) > MAX_TP_SLOPE) return false;
    const p = hit.point.clone(); target.visible = false;
    ctx.fade(() => jumpTo(p)); return true;
  }
  function updateTarget() {
    target.visible = false;
    if (!S.stand || !renderer.xr.isPresenting || ctx.isFading()) return;
    const c = ctx.ctrls.find((k) => k.userData.hand === 'right'); if (!c) return;
    tmpM.identity().extractRotation(c.matrixWorld);
    rc.ray.origin.setFromMatrixPosition(c.matrixWorld); rc.ray.direction.set(0, 0, -1).applyMatrix4(tmpM);
    const r = rc.ray.clone(); if (blocked(r)) return;
    const hit = rayGround(r); if (!hit || slopeAt(hit.point) > MAX_TP_SLOPE) return;   // на обрыв кольцо не показываем
    target.position.copy(hit.point).y += 0.05; target.visible = true;
    const s = 1 + 0.06 * Math.sin(performance.now() / 180); ringM.scale.set(s, s, 1); edgeM.scale.set(s, s, 1);
    c.userData.line.scale.z = hit.dist;
  }

  // ---------- кадр ----------
  function update() {
    if (Math.abs(qWant - Q) >= 0.05 && performance.now() - qAt > 2500 && st.patch && !st.busy) { Q = qWant; qAt = performance.now(); scatter(); }
    if (st.area && S.area !== st.area) { st.gen++; dropPatch(); st.area = null; st.dem = null; st.demP = null; } // смена места
    if (!S.stand || !S.area) { if (st.patch) dropPatch(); target.visible = false; coarseU.uFxC.value.z = 0; return; }
    hookCoarse(); fxFor(S.area); coarseU.uFxC.value.set(1 / G().scale, G().min, S.exag === 1 ? 1 : 0, 0);
    camera.getWorldPosition(head);
    const [lon, lat] = ctx.sceneToLL(head.x, head.z), c = centerFor(lon, lat), p = st.patch;
    if (!st.busy && (!p || Math.hypot(c.ex - p.ex, c.ny - p.ny) > (nav.alt > 30 ? P.rebuildHigh : P.rebuild))) build(lon, lat);
    updateTarget();
    if (p && !st.busy && st.scat && Math.hypot(((lon - G().lon0) * G().mPerLon) - st.scat.hx, (p.ny0 - (lat - G().lat0) * G().mPerLat) - st.scat.hy) > SC.rebuild) scatter();
  }
  function onStand() { if (!S.area) return; st.gen++; st.busy = false; camera.getWorldPosition(head); build(S.stand.lon, S.stand.lat); }
  function onExit() { st.gen++; st.busy = false; dropPatch(); target.visible = false; }

  let saved = null;
  function show(v) { // для сравнения «до/после»: спрятать участок и вернуть грубый рельеф
    if (!st.patch) return; st.patch.grp.visible = v;
    if (!v) { saved = clip.value.clone(); clip.value.set(1, 0, -1, 0); } else if (saved) clip.value.copy(saved);
  }
  const api = { setQuality, get quality() { return Q; }, _rescatter: () => scatter(), scatterInfo: () => st.scat && { n: st.scat.n, rocks: st.scat.rocks, bushes: st.scat.bushes, tris: st.scat.tris, verts: st.scat.verts, calls: st.scat.calls, ms: +st.scat.ms.toFixed(1), parts: st.scat.parts, theme: st.scat.theme, byType: st.scat.byType }, _move: (...a) => ctx.moveStand(...a), show, update, onStand, onExit, elevAt, teleportRay, rayGround, slopeAt, P, N, get patch() { return st.patch; }, get busy() { return st.busy; }, target, coarseElev, demElevAt: (lon, lat) => (st.dem ? demElev(st.dem, lon, lat) : null) };
  window.__walk = api;   // для тестов
  return api;
}
