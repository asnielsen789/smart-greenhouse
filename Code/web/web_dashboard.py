"""Smart Greenhouse Dashboard — Flask app with inline HTML."""

from datetime import datetime, timezone
from pathlib import Path

import psycopg2
import psycopg2.extras
from flask import Flask, Response, jsonify, redirect, request, send_file

app = Flask(__name__)

DB_CONFIG = dict(host="localhost", dbname="greenhouse", user="greenhouse", password="greenhouse")
IMAGE_DIR = Path(__file__).resolve().parent.parent / "iot" / "images"


def db():
    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = True
    return conn


def ago(dt):
    if not dt:
        return "never"
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    delta = datetime.now(timezone.utc) - dt
    s = int(delta.total_seconds())
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    return f"{s // 86400}d ago"


# ── Shared HTML ──────────────────────────────────────────────────────

STYLE = """
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
       margin: 0; padding: 20px; background: #0f1117; color: #e0e0e0; }
a { color: #58a6ff; text-decoration: none; }
a:hover { text-decoration: underline; }
h1 { color: #fff; margin-bottom: 5px; }
h2 { color: #ccc; border-bottom: 1px solid #333; padding-bottom: 8px; }
.subtitle { color: #888; margin-bottom: 30px; }
nav { margin-bottom: 30px; padding: 12px 0; border-bottom: 1px solid #333; }
nav a { margin-right: 20px; font-weight: 500; }
nav a.active { color: #fff; border-bottom: 2px solid #58a6ff; padding-bottom: 10px; }
.stats { display: flex; gap: 15px; margin-bottom: 25px; }
.stat { background: #161b22; padding: 16px 24px; border-radius: 8px; border: 1px solid #30363d; }
.stat-val { font-size: 28px; font-weight: bold; color: #fff; }
.stat-label { font-size: 13px; color: #888; margin-top: 4px; }
table { width: 100%; border-collapse: collapse; background: #161b22;
        border-radius: 8px; overflow: hidden; border: 1px solid #30363d; }
th { text-align: left; padding: 12px 16px; background: #1c2129; color: #999;
     font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }
td { padding: 12px 16px; border-top: 1px solid #21262d; }
tr:hover { background: #1c2129; }
.badge { display: inline-block; padding: 3px 10px; border-radius: 12px;
         font-size: 12px; font-weight: 600; }
.badge-online { background: #1b4332; color: #52c41a; }
.badge-offline { background: #3b1a1a; color: #f5222d; }
.badge-pending { background: #3b2e00; color: #faad14; }
.badge-confirmed { background: #1b4332; color: #52c41a; }
.badge-false-positive { background: #1c2129; color: #888; }
.badge-disease { background: #3b1a1a; color: #f5222d; }
.badge-healthy { background: #1b4332; color: #52c41a; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }
.card { background: #161b22; border: 1px solid #30363d; border-radius: 8px;
        overflow: hidden; }
.card img { width: 100%; height: 160px; object-fit: cover; }
.card-body { padding: 10px; font-size: 13px; }
.card-body .time { color: #888; }
.card-body .pred { margin-top: 4px; }
.first-detection { border: 2px solid #f5222d !important; }
.btn { display: inline-block; padding: 6px 14px; border-radius: 6px; font-size: 13px;
       font-weight: 500; cursor: pointer; border: 1px solid #30363d; background: #21262d;
       color: #e0e0e0; margin-right: 6px; }
.btn:hover { background: #30363d; text-decoration: none; }
.btn-confirm { border-color: #52c41a; color: #52c41a; }
.btn-false { border-color: #888; color: #888; }
.notif-card { display: flex; gap: 16px; background: #161b22; border: 1px solid #30363d;
              border-radius: 8px; padding: 16px; margin-bottom: 12px; align-items: flex-start; }
.notif-card img { width: 160px; height: 120px; object-fit: cover; border-radius: 6px; }
.notif-body { flex: 1; }
.notif-body h3 { margin: 0 0 6px 0; color: #fff; }
.notif-meta { color: #888; font-size: 13px; }
.notif-actions { margin-top: 10px; }
.thumb { width: 60px; height: 45px; object-fit: cover; border-radius: 4px; }
.modal-overlay { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%;
                 background: rgba(0,0,0,0.85); z-index: 1000; cursor: pointer;
                 justify-content: center; align-items: center; }
.modal-overlay.active { display: flex; }
.modal-overlay img { max-width: 90vw; max-height: 90vh; object-fit: contain; border-radius: 8px; }
.card img, .notif-card img, .thumb { cursor: pointer; }
"""


def page(title, nav_active, body):
    return f"""<!DOCTYPE html>
<html><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Smart Greenhouse</title>
<style>{STYLE}</style>
</head><body>
<h1>Smart Greenhouse</h1>
<p class="subtitle">Monitoring Dashboard</p>
<nav>
  <a href="/" class="{'active' if nav_active == 'dashboard' else ''}">Dashboard</a>
  <a href="/notifications" class="{'active' if nav_active == 'notifications' else ''}">Notifications</a>
</nav>
{body}
<div class="modal-overlay" id="modal" onclick="this.classList.remove('active')">
  <img id="modal-img" src="">
</div>
<script>
document.addEventListener('click', function(e) {{
  if (e.target.tagName === 'IMG' && e.target.src && !e.target.closest('.modal-overlay')) {{
    document.getElementById('modal-img').src = e.target.src;
    document.getElementById('modal').classList.add('active');
  }}
}});
document.addEventListener('keydown', function(e) {{
  if (e.key === 'Escape') document.getElementById('modal').classList.remove('active');
}});
</script>
</body></html>"""


# ── Dashboard (US2) ──────────────────────────────────────────────────

@app.route("/")
def dashboard():
    conn = db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("SELECT COUNT(*) AS total FROM devices")
    total = cur.fetchone()["total"]

    cur.execute("""SELECT COUNT(*) AS online FROM devices
                   WHERE last_seen > NOW() - INTERVAL '30 seconds'""")
    online = cur.fetchone()["online"]

    cur.execute("""SELECT COUNT(*) AS total FROM captures
                   WHERE captured_at > NOW() - INTERVAL '1 hour'""")
    captures_1h = cur.fetchone()["total"]

    cur.execute("""SELECT COUNT(*) AS total FROM notifications
                   WHERE status = 'pending'""")
    pending = cur.fetchone()["total"]

    cur.execute("""
        SELECT d.*,
               c.captured_at AS last_capture,
               c.file_path AS last_image,
               c.size_bytes
        FROM devices d
        LEFT JOIN LATERAL (
            SELECT captured_at, file_path, size_bytes
            FROM captures WHERE device_id = d.device_id
            ORDER BY captured_at DESC LIMIT 1
        ) c ON true
        ORDER BY d.last_seen DESC NULLS LAST
    """)
    devices = cur.fetchall()
    cur.close()
    conn.close()

    rows = ""
    for d in devices:
        is_online = d["last_seen"] and (datetime.now(timezone.utc) - d["last_seen"]).total_seconds() < 30
        status_badge = '<span class="badge badge-online">online</span>' if is_online else '<span class="badge badge-offline">offline</span>'
        thumb = ""
        if d["last_image"]:
            thumb = f'<img class="thumb" src="/image/{d["device_id"]}/{Path(d["last_image"]).name}">'
        rows += f"""<tr>
            <td><a href="/camera/{d['device_id']}">{d['device_id']}</a></td>
            <td>{status_badge}</td>
            <td>{ago(d['last_seen'])}</td>
            <td>{ago(d['last_capture']) if d['last_capture'] else 'no captures'}</td>
            <td>{thumb}</td>
            <td>{d.get('rssi', '—') or '—'} dBm</td>
        </tr>"""

    body = f"""
    <div class="stats">
        <div class="stat"><div class="stat-val">{total}</div><div class="stat-label">Total Cameras</div></div>
        <div class="stat"><div class="stat-val">{online}</div><div class="stat-label">Online</div></div>
        <div class="stat"><div class="stat-val">{captures_1h}</div><div class="stat-label">Captures (1h)</div></div>
        <div class="stat"><div class="stat-val">{pending}</div><div class="stat-label">Pending Alerts</div></div>
    </div>
    <h2>Cameras</h2>
    <table>
        <tr><th>Device ID</th><th>Status</th><th>Last Seen</th><th>Last Capture</th><th>Preview</th><th>RSSI</th></tr>
        {rows}
    </table>
    <script>
    setInterval(async () => {{
      try {{
        const r = await fetch('/api/dashboard');
        const d = await r.json();
        document.querySelectorAll('.stat-val')[0].textContent = d.total;
        document.querySelectorAll('.stat-val')[1].textContent = d.online;
        document.querySelectorAll('.stat-val')[2].textContent = d.captures_1h;
        document.querySelectorAll('.stat-val')[3].textContent = d.pending;
        const tbody = document.querySelector('table');
        let rows = '<tr><th>Device ID</th><th>Status</th><th>Last Seen</th><th>Last Capture</th><th>Preview</th><th>RSSI</th></tr>';
        d.devices.forEach(dev => {{
          const badge = dev.online
            ? '<span class="badge badge-online">online</span>'
            : '<span class="badge badge-offline">offline</span>';
          const thumb = dev.thumb ? `<img class="thumb" src="${{dev.thumb}}">` : '';
          rows += `<tr>
            <td><a href="/camera/${{dev.device_id}}">${{dev.device_id}}</a></td>
            <td>${{badge}}</td><td>${{dev.last_seen}}</td><td>${{dev.last_capture}}</td>
            <td>${{thumb}}</td><td>${{dev.rssi || '—'}} dBm</td></tr>`;
        }});
        tbody.innerHTML = rows;
      }} catch(e) {{}}
    }}, 5000);
    </script>
    """
    return page("Dashboard", "dashboard", body)


# ── Camera Timeline (US4) ───────────────────────────────────────────

@app.route("/camera/<device_id>")
def camera_timeline(device_id):
    conn = db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("SELECT * FROM devices WHERE device_id = %s", (device_id,))
    device = cur.fetchone()
    if not device:
        return "Device not found", 404

    cur.execute("""
        SELECT c.*, p.predicted_class, p.confidence
        FROM captures c
        LEFT JOIN predictions p ON p.capture_id = c.id
        WHERE c.device_id = %s
        ORDER BY c.captured_at DESC
        LIMIT 200
    """, (device_id,))
    captures = cur.fetchall()

    # Find first disease detection
    cur.execute("""
        SELECT c.id FROM captures c
        JOIN predictions p ON p.capture_id = c.id
        WHERE c.device_id = %s AND p.predicted_class != 'Healthy' AND p.confidence >= 0.5
        ORDER BY c.captured_at ASC LIMIT 1
    """, (device_id,))
    first_disease = cur.fetchone()
    first_disease_id = first_disease["id"] if first_disease else None

    cur.close()
    conn.close()

    is_online = device["last_seen"] and (datetime.now(timezone.utc) - device["last_seen"]).total_seconds() < 30
    status_badge = '<span class="badge badge-online">online</span>' if is_online else '<span class="badge badge-offline">offline</span>'

    cards = ""
    for c in captures:
        filename = Path(c["file_path"]).name
        pred = ""
        highlight = ""
        if c["predicted_class"]:
            cls = c["predicted_class"]
            conf = c["confidence"]
            badge_cls = "badge-healthy" if cls.lower() == "healthy" else "badge-disease"
            pred = f'<div class="pred"><span class="badge {badge_cls}">{cls}</span> {conf:.0%}</div>'
        if c["id"] == first_disease_id:
            highlight = " first-detection"
        cards += f"""<div class="card{highlight}">
            <img src="/image/{device_id}/{filename}" loading="lazy">
            <div class="card-body">
                <div class="time">{c['captured_at'].strftime('%H:%M:%S — %d %b')}</div>
                {pred}
            </div>
        </div>"""

    body = f"""
    <h2><a href="/">← Cameras</a> / {device_id} {status_badge}</h2>
    <p>IP: {device.get('ip_address', '—')} · RSSI: {device.get('rssi', '—')} dBm ·
       Provisioned: {device['provisioned_at'].strftime('%Y-%m-%d %H:%M') if device['provisioned_at'] else '—'} ·
       {len(captures)} captures shown</p>
    <div class="grid" id="grid">{cards if cards else '<p>No captures yet.</p>'}</div>
    <script>
    let newest = '{captures[0]["captured_at"].isoformat() if captures else "1970-01-01T00:00:00+00:00"}';
    setInterval(async () => {{
      try {{
        const r = await fetch(`/api/camera/{device_id}/new?since=${{encodeURIComponent(newest)}}`);
        const d = await r.json();
        if (d.captures.length === 0) return;
        const grid = document.getElementById('grid');
        if (grid.querySelector('p')) grid.innerHTML = '';
        d.captures.forEach(c => {{
          let pred = '';
          if (c.predicted_class) {{
            const cls = c.predicted_class.toLowerCase() === 'healthy' ? 'badge-healthy' : 'badge-disease';
            pred = `<div class="pred"><span class="badge ${{cls}}">${{c.predicted_class}}</span> ${{Math.round(c.confidence*100)}}%</div>`;
          }}
          grid.insertAdjacentHTML('afterbegin',
            `<div class="card"><img src="${{c.src}}" loading="lazy"><div class="card-body"><div class="time">${{c.time}}</div>${{pred}}</div></div>`);
        }});
        newest = d.captures[0].iso;
      }} catch(e) {{}}
    }}, 5000);
    </script>
    """
    return page(f"Camera {device_id}", "dashboard", body)


# ── Notifications (US3) ─────────────────────────────────────────────

@app.route("/notifications")
def notifications():
    conn = db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("""
        SELECT n.*, c.file_path
        FROM notifications n
        JOIN predictions p ON p.id = n.prediction_id
        JOIN captures c ON c.id = p.capture_id
        ORDER BY n.created_at DESC
        LIMIT 100
    """)
    notifs = cur.fetchall()
    cur.close()
    conn.close()

    pending_html = ""
    resolved_html = ""

    for n in notifs:
        filename = Path(n["file_path"]).name
        badge_cls = f"badge-{n['status']}"
        badge = f'<span class="badge {badge_cls}">{n["status"]}</span>'

        card = f"""<div class="notif-card">
            <img src="/image/{n['device_id']}/{filename}">
            <div class="notif-body">
                <h3>{n['predicted_class']} {badge}</h3>
                <div class="notif-meta">
                    Camera: <a href="/camera/{n['device_id']}">{n['device_id']}</a><br>
                    Confidence: {n['confidence']:.0%}<br>
                    Detected: {n['created_at'].strftime('%Y-%m-%d %H:%M:%S')}
                    {f"<br>Resolved: {n['resolved_at'].strftime('%Y-%m-%d %H:%M:%S')} — {n['resolution']}" if n['resolved_at'] else ""}
                </div>
                <div class="notif-actions">
        """

        if n["status"] == "pending":
            card += f"""
                    <a class="btn btn-confirm" href="/notification/{n['id']}/resolve?resolution=confirmed">Confirmed</a>
                    <a class="btn btn-false" href="/notification/{n['id']}/resolve?resolution=false_positive">False Positive</a>
            """

        card += "</div></div></div>"

        if n["status"] == "pending":
            pending_html += card
        else:
            resolved_html += card

    body = f"""
    <h2>Pending Alerts</h2>
    {pending_html if pending_html else '<p>No pending alerts.</p>'}
    <h2>Resolved</h2>
    {resolved_html if resolved_html else '<p>No resolved notifications yet.</p>'}
    """
    return page("Notifications", "notifications", body)


@app.route("/notification/<int:notif_id>/resolve")
def resolve_notification(notif_id):
    resolution = request.args.get("resolution", "confirmed")
    conn = db()
    cur = conn.cursor()
    cur.execute("""
        UPDATE notifications SET status = %s, resolved_at = NOW(), resolution = %s
        WHERE id = %s
    """, (resolution, resolution, notif_id))
    cur.close()
    conn.close()
    return redirect("/notifications")


# ── JSON API for AJAX polling ────────────────────────────────────────

@app.route("/api/dashboard")
def api_dashboard():
    conn = db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT COUNT(*) AS total FROM devices")
    total = cur.fetchone()["total"]
    cur.execute("SELECT COUNT(*) AS online FROM devices WHERE last_seen > NOW() - INTERVAL '30 seconds'")
    online = cur.fetchone()["online"]
    cur.execute("SELECT COUNT(*) AS total FROM captures WHERE captured_at > NOW() - INTERVAL '1 hour'")
    captures_1h = cur.fetchone()["total"]
    cur.execute("SELECT COUNT(*) AS total FROM notifications WHERE status = 'pending'")
    pending = cur.fetchone()["total"]
    cur.execute("""
        SELECT d.device_id, d.status, d.last_seen, d.rssi,
               c.captured_at AS last_capture, c.file_path AS last_image
        FROM devices d
        LEFT JOIN LATERAL (
            SELECT captured_at, file_path FROM captures
            WHERE device_id = d.device_id ORDER BY captured_at DESC LIMIT 1
        ) c ON true
        ORDER BY d.last_seen DESC NULLS LAST
    """)
    devices = []
    for d in cur.fetchall():
        is_online = d["last_seen"] and (datetime.now(timezone.utc) - d["last_seen"]).total_seconds() < 30
        devices.append({
            "device_id": d["device_id"],
            "online": is_online,
            "last_seen": ago(d["last_seen"]),
            "last_capture": ago(d["last_capture"]) if d["last_capture"] else "no captures",
            "thumb": f"/image/{d['device_id']}/{Path(d['last_image']).name}" if d["last_image"] else None,
            "rssi": d["rssi"],
        })
    cur.close()
    conn.close()
    return jsonify(total=total, online=online, captures_1h=captures_1h, pending=pending, devices=devices)


@app.route("/api/camera/<device_id>/new")
def api_camera_new(device_id):
    since = request.args.get("since", "1970-01-01T00:00:00+00:00")
    conn = db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""
        SELECT c.id, c.captured_at, c.file_path, p.predicted_class, p.confidence
        FROM captures c
        LEFT JOIN predictions p ON p.capture_id = c.id
        WHERE c.device_id = %s AND c.captured_at > %s
        ORDER BY c.captured_at DESC
    """, (device_id, since))
    captures = []
    for c in cur.fetchall():
        captures.append({
            "id": c["id"],
            "time": c["captured_at"].strftime("%H:%M:%S — %d %b"),
            "iso": c["captured_at"].isoformat(),
            "src": f"/image/{device_id}/{Path(c['file_path']).name}",
            "predicted_class": c["predicted_class"],
            "confidence": c["confidence"],
        })
    cur.close()
    conn.close()
    return jsonify(captures=captures)


# ── Image serving ────────────────────────────────────────────────────

@app.route("/image/<device_id>/<filename>")
def serve_image(device_id, filename):
    path = IMAGE_DIR / device_id / filename
    if not path.is_file():
        return "Not found", 404
    return send_file(path, mimetype="image/jpeg")


# ── Main ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"Image directory: {IMAGE_DIR}")
    app.run(host="0.0.0.0", port=5000, debug=True)
