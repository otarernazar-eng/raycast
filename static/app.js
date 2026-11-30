let currentLang = "ru";
let metaData = null;
let mapData = null;
let lastTrip = null;
let lastAssessment = null;

const $ = (id) => document.getElementById(id);

function project(lon, lat) {
  // Mangystau bounding box: lon [49.8, 55.6], lat [42.6, 45.6]
  const x = ((lon - 49.8) / (55.6 - 49.8)) * 740 + 30;
  const y = 490 - ((lat - 42.6) / (45.6 - 42.6)) * 460;
  return [x, y];
}

function renderMap(activeEdgeIds = [], riskEdgeIds = []) {
  if (!mapData || !metaData) return;
  const svg = $("map-svg");
  const activeSet = new Set(activeEdgeIds);
  const riskSet = new Set(riskEdgeIds);
  let html = "";

  // Coverage polygons
  for (const f of mapData.coverage.features || []) {
    const pts = (f.geometry.coordinates[0] || []).map(([lo, la]) => project(lo, la).join(",")).join(" ");
    html += `<polygon points="${pts}" fill="rgba(56,189,248,0.12)" stroke="rgba(56,189,248,0.3)" stroke-width="1"/>`;
  }
  // Sor polygons
  for (const f of mapData.sor.features || []) {
    const pts = (f.geometry.coordinates[0] || []).map(([lo, la]) => project(lo, la).join(",")).join(" ");
    html += `<polygon points="${pts}" fill="rgba(245,158,11,0.28)" stroke="#f59e0b" stroke-width="1.2"/>`;
  }
  // Restricted polygons
  for (const f of mapData.restricted.features || []) {
    const pts = (f.geometry.coordinates[0] || []).map(([lo, la]) => project(lo, la).join(",")).join(" ");
    html += `<polygon points="${pts}" fill="rgba(239,68,68,0.12)" stroke="#ef4444" stroke-dasharray="4 3" stroke-width="1.2"/>`;
  }
  // Cliffs
  for (const f of mapData.cliffs.features || []) {
    const pts = (f.geometry.coordinates || []).map(([lo, la]) => project(lo, la).join(",")).join(" ");
    html += `<polyline points="${pts}" fill="none" stroke="#c084fc" stroke-width="2.5"/>`;
  }
  // Roads (base)
  for (const f of mapData.roads.features || []) {
    const eid = f.properties.id;
    if (eid.endsWith("_REV")) continue;
    const [p1, p2] = f.geometry.coordinates;
    const [x1, y1] = project(p1[0], p1[1]);
    const [x2, y2] = project(p2[0], p2[1]);
    const stroke = f.properties.surface === "асфальт" ? "#475569" : "#334155";
    const dash = f.properties.surface === "асфальт" ? "" : 'stroke-dasharray="3 3"';
    html += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" stroke-width="1.6" ${dash}/>`;
  }
  // Highlighted active route edges
  for (const f of mapData.roads.features || []) {
    const eid = f.properties.id;
    if (!activeSet.has(eid)) continue;
    const [p1, p2] = f.geometry.coordinates;
    const [x1, y1] = project(p1[0], p1[1]);
    const [x2, y2] = project(p2[0], p2[1]);
    const isRisk = riskSet.has(eid);
    html += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${isRisk ? "#ef4444" : "#22c55e"}" stroke-width="4" stroke-linecap="round"/>`;
  }
  // Nodes
  const keyLabels = new Set(["AKTAU", "ZHANAOZEN", "SHETPE", "BOZZHYRA", "TUZBAIR", "BEKET_ATA", "FORT_SHEVCHENKO", "SHERKALA", "BEINEU", "USTYURT_RESERVE"]);
  for (const n of metaData.nodes) {
    if (n.id.startsWith("FUEL_")) continue;
    const [x, y] = project(n.coordinates[0], n.coordinates[1]);
    const col = n.type === "sacred" ? "#fbbf24" : (n.type === "settlement" ? "#38bdf8" : "#cbd5e1");
    html += `<circle cx="${x}" cy="${y}" r="${keyLabels.has(n.id) ? 4.5 : 3}" fill="${col}" stroke="#09101d" stroke-width="1"><title>${n.name_ru}</title></circle>`;
    if (keyLabels.has(n.id)) {
      const lbl = n[`name_${currentLang}`] || n.name_ru;
      const shortLbl = lbl.split("(")[0].trim().slice(0, 18);
      html += `<text x="${x + 6}" y="${y + 3}" fill="#e2e8f0" font-size="10">${shortLbl}</text>`;
    }
  }
  svg.innerHTML = html;
}

function populateSelects() {
  const nodes = metaData.nodes.filter((n) => !n.id.startsWith("FUEL_"));
  const buildOpts = (allowEmpty) => {
    let s = allowEmpty ? `<option value="">— нет —</option>` : "";
    for (const n of nodes) {
      const lbl = n[`name_${currentLang}`] || n.name_ru;
      s += `<option value="${n.id}">${lbl} (${n.id})</option>`;
    }
    return s;
  };
  const prevStart = $("in-start").value || "AKTAU";
  const prevVia = $("in-via").value || "ZHANAOZEN";
  const prevEnd = $("in-end").value || "BOZZHYRA";

  $("in-start").innerHTML = buildOpts(false);
  $("in-via").innerHTML = buildOpts(true);
  $("in-end").innerHTML = buildOpts(false);

  $("in-start").value = prevStart;
  $("in-via").value = prevVia;
  $("in-end").value = prevEnd;
}

function buildTripPayload() {
  const nodes = [$("in-start").value];
  if ($("in-via").value) nodes.push($("in-via").value);
  nodes.push($("in-end").value);

  const stops = [];
  const cliffVal = $("in-cliff").value.trim();
  if (cliffVal !== "") {
    stops.push({ node: nodes[nodes.length - 1], type: "camp", duration_min: 30, distance_to_cliff_m: Number(cliffVal) });
  }
  const fuelStations = Array.from(document.querySelectorAll(".fuel-chk:checked")).map((c) => c.value);

  return {
    trip_id: "UI-TRIP-1",
    days: [{ day: 1, nodes, start_at: $("in-start-at").value.trim(), stops }],
    vehicle: {
      drive: $("in-drive").value,
      full_range_km: Number($("in-range").value),
      fuel_fraction: Number($("in-frac").value),
    },
    vehicles: Number($("in-vehicles").value),
    people: Number($("in-people").value),
    water_l: Number($("in-water").value),
    weather: {
      temp_c: Number($("in-temp").value),
      gust_m_s: Number($("in-gust").value),
      rain_72h_mm: Number($("in-rain").value),
    },
    available_fuel_stations: fuelStations,
  };
}

async function runAssess() {
  const payload = buildTripPayload();
  lastTrip = payload;
  const resp = await fetch("/api/assess", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  lastAssessment = data;

  $("assess-result").style.display = "block";
  const badge = $("res-risk-badge");
  badge.textContent = data.risk.toUpperCase();
  badge.className = `risk-badge risk-${data.risk}`;

  const det = data.calc_details || {};
  $("res-metrics").textContent = det.total_distance_km != null
    ? `${det.total_distance_km} км · ~${det.total_drive_min} мин · вода ${det.water_l_per_person_day} л/чел/сут`
    : "";

  $("res-summary").textContent = data[`summary_${currentLang}`] || data.summary_ru;

  const fList = $("res-factors");
  fList.innerHTML = data.factors.length
    ? data.factors.map((f) => `<li><strong>${f.code}</strong> [${f.segment}, day ${f.day}]<br><span class="muted">${JSON.stringify(f.evidence)}</span></li>`).join("")
    : `<li>Факторов риска не выявлено.</li>`;

  const mList = $("res-mitigations");
  mList.innerHTML = data.mitigations.length
    ? data.mitigations.map((m) => `<li><strong>${m.code}</strong>: ${m[`text_${currentLang}`] || m.text_ru || ""}</li>`).join("")
    : `<li>Дополнительных мер не требуется.</li>`;

  if (data.safe_alternative) {
    $("res-alt").style.display = "block";
    $("res-alt").innerHTML = `<strong>Безопасная альтернатива:</strong> ${data.safe_alternative.distance_km} км (~${data.safe_alternative.drive_min} мин), рёбра: ${data.safe_alternative.edges.join(" → ")}`;
  } else {
    $("res-alt").style.display = "none";
  }

  const activeEdges = (data.segments || []).flatMap((s) => s.edges || []);
  const riskEdges = (data.factors || []).map((f) => f.segment);
  renderMap(activeEdges, riskEdges);
}

async function runAsk(questionText, forceLang = null) {
  const q = (questionText ?? $("ask-input").value).trim();
  if (!q) return;
  $("ask-input").value = q;

  let ctx = null;
  if (lastTrip) {
    const nodes = lastTrip.days[0].nodes;
    ctx = {
      trip_id: lastTrip.trip_id,
      node: nodes[0],
      target: nodes[nodes.length - 1],
      now: lastTrip.days[0].start_at,
      full_range_km: lastTrip.vehicle.full_range_km,
      fuel_fraction: lastTrip.vehicle.fuel_fraction,
      available_fuel_stations: lastTrip.available_fuel_stations.map((s) => `FUEL_${s}`),
    };
  }

  const resp = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ qid: "Q-UI", lang: forceLang || currentLang, question: q, context: ctx }),
  });
  const data = await resp.json();

  $("ask-output").style.display = "block";
  const ab = $("ask-abstain-badge");
  ab.textContent = data.abstained ? "Честный отказ (abstained=true)" : "Подтверждено источником (abstained=false)";
  ab.style.background = data.abstained ? "rgba(245,158,11,0.2)" : "rgba(34,197,94,0.2)";
  $("ask-answer").textContent = data.answer;

  const citDiv = $("ask-citations");
  citDiv.innerHTML = "";
  for (const c of data.citations || []) {
    const btn = document.createElement("button");
    btn.className = "cit-pill";
    btn.textContent = `📎 ${c}`;
    btn.onclick = () => openSource(c);
    citDiv.appendChild(btn);
  }
}

async function openSource(ref) {
  const resp = await fetch(`/api/source?ref=${encodeURIComponent(ref)}`);
  const data = await resp.json();
  $("modal-title").textContent = `Источник: ${ref}`;
  $("modal-body").innerHTML = `<pre>${JSON.stringify(data.record, null, 2)}</pre>`;
  $("source-modal").style.display = "grid";
}

async function runSos() {
  const payload = {
    lat: $("sos-lat").value === "" ? null : Number($("sos-lat").value),
    lon: $("sos-lon").value === "" ? null : Number($("sos-lon").value),
    people: Number($("sos-people").value),
    vehicle: $("sos-vehicle").value,
    water_l: Number($("sos-water").value),
    incident: $("sos-incident").value,
    return_deadline: $("sos-deadline").value.trim() || null,
    lang: currentLang,
  };
  const resp = await fetch("/api/sos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (!data.ready) {
    $("sos-status").textContent = data.message;
    $("sos-preview").textContent = "";
    $("sos-len").textContent = "0 / 160 ASCII";
    return;
  }
  $("sos-status").textContent = `● ${data.status_label}`;
  $("sos-preview").textContent = data.sos_text;
  $("sos-len").textContent = `${data.length} / 160 ASCII`;
  $("btn-sms-link").href = data.sms_uri;
  if (data.return_deadline) {
    localStorage.setItem("safetrip_checkin", data.return_deadline);
    $("checkin-saved").textContent = `Контрольное время сохранено локально: ${data.return_deadline}`;
  }
}

function applyPreset(name) {
  if (name === "bozzhyra_rain") {
    $("in-start").value = "AKTAU"; $("in-via").value = "ZHANAOZEN"; $("in-end").value = "BOZZHYRA";
    $("in-drive").value = "4WD"; $("in-vehicles").value = 1; $("in-rain").value = 8; $("in-temp").value = 16; $("in-cliff").value = "";
  } else if (name === "tuzbair_2wd") {
    $("in-start").value = "SHETPE"; $("in-via").value = ""; $("in-end").value = "TUZBAIR";
    $("in-drive").value = "2WD"; $("in-vehicles").value = 1; $("in-rain").value = 0; $("in-temp").value = 22; $("in-cliff").value = 25;
  } else if (name === "beket_ata") {
    $("in-start").value = "AKTAU"; $("in-via").value = "ZHANAOZEN"; $("in-end").value = "BEKET_ATA";
    $("in-drive").value = "4WD"; $("in-vehicles").value = 2; $("in-rain").value = 0; $("in-temp").value = 20; $("in-cliff").value = "";
  } else if (name === "sherkala_safe") {
    $("in-start").value = "AKTAU"; $("in-via").value = "SHETPE"; $("in-end").value = "SHERKALA";
    $("in-drive").value = "2WD"; $("in-vehicles").value = 1; $("in-rain").value = 0; $("in-temp").value = 20; $("in-cliff").value = "";
  }
  runAssess();
}

async function init() {
  const [mResp, gResp] = await Promise.all([fetch("/api/meta"), fetch("/api/map")]);
  metaData = await mResp.json();
  mapData = await gResp.json();

  $("data-date").textContent = `Данные: ${metaData.data_as_of}`;
  $("disclaimer-bar").textContent = metaData.disclaimer_ru;
  populateSelects();
  renderMap();

  const savedCheckin = localStorage.getItem("safetrip_checkin");
  if (savedCheckin) {
    $("checkin-saved").textContent = `Сохранённое контрольное время: ${savedCheckin}`;
  }

  document.querySelectorAll(".tab").forEach((t) => {
    t.onclick = () => {
      document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((x) => x.classList.remove("active"));
      t.classList.add("active");
      $(`panel-${t.dataset.tab}`).classList.add("active");
    };
  });

  document.querySelectorAll(".lang-btn").forEach((b) => {
    b.onclick = () => {
      currentLang = b.dataset.lang;
      document.querySelectorAll(".lang-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      $("disclaimer-bar").textContent = metaData[`disclaimer_${currentLang}`];
      populateSelects();
      if (lastAssessment) runAssess();
      else renderMap();
    };
  });

  document.querySelectorAll("[data-preset]").forEach((b) => {
    b.onclick = () => applyPreset(b.dataset.preset);
  });
  document.querySelectorAll(".ask-chip").forEach((b) => {
    b.onclick = () => runAsk(b.dataset.q, b.dataset.lang);
  });

  $("btn-assess").onclick = runAssess;
  $("btn-ask").onclick = () => runAsk();
  $("ask-input").onkeydown = (e) => { if (e.key === "Enter") runAsk(); };
  $("btn-copy-to-ask").onclick = () => {
    document.querySelector('[data-tab="ask"]').click();
  };
  $("btn-sos").onclick = runSos;
  $("btn-copy-sos").onclick = () => {
    navigator.clipboard?.writeText($("sos-preview").textContent);
  };
  $("modal-close").onclick = () => { $("source-modal").style.display = "none"; };
  $("source-modal").onclick = (e) => { if (e.target.id === "source-modal") $("source-modal").style.display = "none"; };

  // Run initial Bozzhyra demo scenario
  applyPreset("bozzhyra_rain");
}

init();
