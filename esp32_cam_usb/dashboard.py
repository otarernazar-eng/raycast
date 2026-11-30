from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, List

import psycopg2
import psycopg2.extras
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

BASE_DIR = Path(__file__).parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import db  # noqa: E402
from core import authorize_delete, dashboard_port, redact  # noqa: E402
from db import ensure_schema, get_database_url  # noqa: E402

app = FastAPI(title="ESP32-CAM AI Incidents Dashboard")


def fetch_incidents(limit: int = 100) -> List[dict[str, Any]]:
    conn = db.connect()
    try:
        ensure_schema(conn)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, detected_at, description, confidence, reason, provider,
                       lat, lon, maps_url, bbox_x1, bbox_y1, bbox_x2, bbox_y2,
                       photo_mime, photo_base64
                FROM person_matches
                ORDER BY detected_at DESC, id DESC
                LIMIT %s;
                """,
                (limit,),
            )
            rows = cur.fetchall()
            out = []
            for r in rows:
                d = dict(r)
                if d.get("detected_at") is not None:
                    d["detected_at"] = d["detected_at"].isoformat()
                out.append(d)
            return out
    finally:
        conn.close()


@app.get("/api/incidents")
def api_incidents(limit: int = 100) -> dict[str, Any]:
    try:
        items = fetch_incidents(limit=min(max(limit, 1), 500))
        return {"ok": True, "count": len(items), "incidents": items}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=redact(exc)) from exc


@app.delete("/api/incidents/{incident_id}")
def api_delete_incident(incident_id: int, request: Request) -> dict[str, Any]:
    # Защита: токен смены (X-Shift-Token, HMAC, секрет SAFETRIP_SHIFT_SECRET).
    # Секрет не задан = демо: удалять можно только с 127.0.0.1.
    ok, why = authorize_delete(
        request.headers.get("X-Shift-Token"),
        os.getenv("SAFETRIP_SHIFT_SECRET"),
        request.client.host if request.client else None,
    )
    if not ok:
        raise HTTPException(status_code=401 if "token" in why else 403, detail=why)
    conn = db.connect()
    try:
        ensure_schema(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM person_matches WHERE id = %s RETURNING id;", (incident_id,))
            deleted = cur.fetchone()
        conn.commit()
        if not deleted:
            raise HTTPException(status_code=404, detail="Incident not found")
        return {"ok": True, "deleted_id": incident_id}
    finally:
        conn.close()


HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ESP32-CAM AI — Дэшборд инцидентов</title>
  <style>
    :root {
      --bg: #ffffff;
      --panel: #faf8f5;
      --panel-2: #f3eee7;
      --border: #e5ddd2;
      --border-hover: #b08d57;
      --text: #14110f;
      --muted: #6e5c4b;
      --yellow: #facc15;
      --yellow-hover: #eab308;
      --brown: #5c4028;
      --brown-soft: #f5efe6;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      letter-spacing: -0.01em;
    }
    header {
      background: rgba(255, 255, 255, 0.94);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
      padding: 18px 28px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      position: sticky;
      top: 0;
      z-index: 10;
    }
    .title-wrap { display: flex; align-items: center; gap: 12px; }
    .dot {
      width: 9px; height: 9px; border-radius: 50%;
      background: var(--yellow);
      border: 1.5px solid var(--text);
    }
    h1 { font-size: 16px; font-weight: 700; color: var(--text); }
    .sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
    .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    input[type="search"] {
      background: var(--panel);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 8px 12px;
      border-radius: 6px;
      min-width: 240px;
      font-size: 13px;
      outline: none;
    }
    input[type="search"]::placeholder { color: #9c8a78; }
    input[type="search"]:focus { border-color: var(--brown); background: #fff; }
    button {
      background: var(--yellow);
      color: var(--text);
      border: 1px solid #d4a70c;
      padding: 8px 14px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s ease;
    }
    button:hover { background: var(--yellow-hover); }
    main { max-width: 1240px; margin: 0 auto; padding: 28px 28px 56px; }
    .stats {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 12px;
      margin-bottom: 28px;
    }
    .stat {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 16px 18px;
    }
    .stat .label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin-bottom: 8px;
    }
    .stat .value { font-size: 24px; font-weight: 700; color: var(--text); }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
      gap: 18px;
    }
    .card {
      background: #ffffff;
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }
    .card:hover { border-color: var(--border-hover); box-shadow: 0 6px 20px rgba(92, 64, 40, 0.08); }
    .photo-wrap {
      position: relative;
      background: #14110f;
      height: 220px;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      cursor: zoom-in;
      border-bottom: 1px solid var(--border);
    }
    .photo-wrap img { width: 100%; height: 100%; object-fit: cover; }
    .badge {
      position: absolute;
      top: 10px;
      left: 10px;
      background: var(--yellow);
      color: var(--text);
      font-size: 11px;
      font-weight: 700;
      padding: 3px 8px;
      border-radius: 4px;
    }
    .provider-badge {
      position: absolute;
      top: 10px;
      right: 10px;
      background: rgba(20, 17, 15, 0.85);
      border: 1px solid var(--brown);
      color: #f5efe6;
      font-size: 11px;
      padding: 3px 8px;
      border-radius: 4px;
    }
    .body { padding: 16px 18px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
    .desc { font-size: 15px; font-weight: 700; color: var(--text); }
    .reason { font-size: 13px; color: var(--muted); line-height: 1.45; }
    .meta {
      font-size: 12px;
      color: var(--brown);
      display: flex;
      flex-direction: column;
      gap: 4px;
      margin-top: auto;
      padding-top: 12px;
      border-top: 1px solid var(--border);
    }
    .actions {
      display: flex;
      gap: 8px;
      margin-top: 12px;
    }
    .actions a {
      flex: 1;
      text-align: center;
      text-decoration: none;
      background: var(--yellow);
      color: var(--text);
      border: 1px solid #d4a70c;
      padding: 8px 12px;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 600;
      transition: background 0.15s ease;
    }
    .actions a:hover { background: var(--yellow-hover); }
    .actions button.del {
      background: var(--brown-soft);
      border: 1px solid var(--border);
      color: var(--brown);
      padding: 8px 12px;
      font-size: 12px;
      font-weight: 500;
    }
    .actions button.del:hover { background: #ebe1d3; color: var(--text); border-color: var(--brown); }
    .empty {
      background: var(--panel);
      border: 1px dashed var(--border);
      border-radius: 10px;
      padding: 56px 20px;
      text-align: center;
      color: var(--muted);
      font-size: 14px;
    }
    .modal {
      position: fixed; inset: 0; background: rgba(20, 17, 15, 0.88);
      display: none; align-items: center; justify-content: center;
      z-index: 100; padding: 20px; cursor: zoom-out;
    }
    .modal.open { display: flex; }
    .modal img { max-width: 95vw; max-height: 90vh; border-radius: 8px; border: 2px solid var(--yellow); }
  </style>
</head>
<body>
  <header>
    <div class="title-wrap">
      <div class="dot" id="statusDot"></div>
      <div>
        <h1>ESP32-CAM AI — Дэшборд инцидентов</h1>
        <div class="sub" id="statusText">Подключено к Neon Postgres • автообновление каждые 5 сек</div>
      </div>
    </div>
    <div class="controls">
      <input type="search" id="searchInput" placeholder="Поиск по описанию или вердикту..." />
      <button onclick="loadIncidents()">Обновить</button>
    </div>
  </header>

  <main>
    <section class="stats">
      <div class="stat"><div class="label">Всего инцидентов</div><div class="value" id="statTotal">—</div></div>
      <div class="stat"><div class="label">Средняя уверенность ИИ</div><div class="value" id="statAvg">—</div></div>
      <div class="stat"><div class="label">Последний инцидент</div><div class="value" style="font-size:15px" id="statLast">—</div></div>
    </section>
    <section id="content"></section>
  </main>

  <div class="modal" id="modal" onclick="this.classList.remove('open')">
    <img id="modalImg" src="" alt="Фото инцидента" />
  </div>

  <script>
    let allIncidents = [];
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

    function fmtDate(iso) {
      if (!iso) return "—";
      try {
        return new Date(iso).toLocaleString("ru-RU");
      } catch {
        return iso;
      }
    }

    function openZoom(src) {
      document.getElementById("modalImg").src = src;
      document.getElementById("modal").classList.add("open");
    }

    async function deleteIncident(id) {
      if (!confirm(`Удалить инцидент #${id} из Neon Postgres?`)) return;
      const call = () => fetch(`/api/incidents/${id}`, {
        method: "DELETE",
        headers: { "X-Shift-Token": sessionStorage.getItem("shift_token") || "" },
      });
      let res = await call();
      if (res.status === 401) {
        const t = prompt("Токен смены (X-Shift-Token) для удаления:");
        if (t) { sessionStorage.setItem("shift_token", t.trim()); res = await call(); }
      }
      if (!res.ok) alert(`Не удалено (HTTP ${res.status}). Нужен действующий токен смены.`);
      loadIncidents();
    }

    function render() {
      const q = (document.getElementById("searchInput").value || "").toLowerCase().trim();
      const filtered = allIncidents.filter(item =>
        !q ||
        (item.description || "").toLowerCase().includes(q) ||
        (item.reason || "").toLowerCase().includes(q)
      );

      document.getElementById("statTotal").textContent = allIncidents.length;
      if (allIncidents.length > 0) {
        const avg = Math.round(allIncidents.reduce((s, x) => s + (x.confidence || 0), 0) / allIncidents.length);
        document.getElementById("statAvg").textContent = avg + "%";
        document.getElementById("statLast").textContent = fmtDate(allIncidents[0].detected_at);
      } else {
        document.getElementById("statAvg").textContent = "—";
        document.getElementById("statLast").textContent = "Пока нет";
      }

      const container = document.getElementById("content");
      if (filtered.length === 0) {
        container.innerHTML = `<div class="empty">Инцидентов пока нет. Как только ESP32-CAM + YOLO + ИИ найдут человека по описанию, карточка с фото и геолокацией появится здесь автоматически.</div>`;
        return;
      }

      container.innerHTML = `<div class="grid">${filtered.map(item => {
        const imgSrc = item.photo_base64
          ? `data:${esc(item.photo_mime || "image/jpeg")};base64,${esc(item.photo_base64)}`
          : "";
        return `
          <article class="card">
            <div class="photo-wrap" onclick="${imgSrc ? `openZoom('${imgSrc}')` : ""}">
              ${imgSrc ? `<img src="${imgSrc}" alt="Инцидент #${esc(item.id)}" />` : `<span style="color:#64748b">Нет фото</span>`}
              <span class="badge">#${esc(item.id)} • ${esc(item.confidence)}%</span>
              <span class="provider-badge">${esc(item.provider || "AI")}</span>
            </div>
            <div class="body">
              <div class="desc">${esc(item.description || "Без описания")}</div>
              <div class="reason">${esc(item.reason || "")}</div>
              <div class="meta">
                <div>🕒 ${esc(fmtDate(item.detected_at))}</div>
                <div>📍 ${Number(item.lat).toFixed(6)}, ${Number(item.lon).toFixed(6)}</div>
              </div>
              <div class="actions">
                <a href="${esc(item.maps_url)}" target="_blank" rel="noopener">Открыть на карте</a>
                <button class="del" onclick="deleteIncident(${Number(item.id)})">Удалить</button>
              </div>
            </div>
          </article>
        `;
      }).join("")}</div>`;
    }

    async function loadIncidents() {
      try {
        const res = await fetch("/api/incidents");
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "API error");
        allIncidents = data.incidents || [];
        document.getElementById("statusDot").style.background = "#facc15";
        document.getElementById("statusText").textContent =
          `Neon Postgres • обновлено в ${new Date().toLocaleTimeString("ru-RU")} (авто каждые 5 сек)`;
        render();
      } catch (err) {
        document.getElementById("statusDot").style.background = "#ef4444";
        document.getElementById("statusText").textContent = "Ошибка БД: " + err.message;
      }
    }

    document.getElementById("searchInput").addEventListener("input", render);
    loadIncidents();
    setInterval(loadIncidents, 5000);
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


if __name__ == "__main__":
    # 8081, а не 8080: 8080 занят 3D-сервером (serve.py). Переопределение: DASHBOARD_PORT.
    uvicorn.run(app, host="127.0.0.1", port=dashboard_port())
