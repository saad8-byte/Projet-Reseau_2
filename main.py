# ─────────────────────────────────────────────────────────────────────────────
# IoT VPN Shield — FastAPI Backend with SQLite + Peer Whitelist
# Launch: uvicorn main:app --host 0.0.0.0 --port 8000 --reload
# ─────────────────────────────────────────────────────────────────────────────

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import asyncio, json, os, sqlite3, hashlib, secrets

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────

DB_PATH = "iot_shield.db"

# Admin token for registering/deleting peers — change this before deploying!
# Set via environment variable: export ADMIN_TOKEN=mysecrettoken
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "rssp2026admin")

app = FastAPI(title="IoT VPN Shield API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the dashboard HTML from the same directory
if os.path.exists("index.html"):
    app.mount("/static", StaticFiles(directory="."), name="static")

# ─────────────────────────────────────────────────────────────────────────────
# DATABASE INIT
# ─────────────────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # Registered peers (whitelist) — must exist before sensor data is accepted
    c.execute("""
        CREATE TABLE IF NOT EXISTS registered_peers (
            sensor_id     TEXT PRIMARY KEY,
            name          TEXT NOT NULL,
            allowed_ip    TEXT NOT NULL,
            wg_public_key TEXT NOT NULL,
            token_hash    TEXT NOT NULL,   -- sha256 of the sensor's secret token
            created_at    TEXT NOT NULL
        )
    """)

    # Sensor readings (time-series)
    c.execute("""
        CREATE TABLE IF NOT EXISTS sensor_readings (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id  TEXT NOT NULL,
            name       TEXT NOT NULL,
            ip         TEXT NOT NULL,
            value      REAL NOT NULL,
            unit       TEXT NOT NULL,
            status     TEXT NOT NULL,
            vpn_active INTEGER NOT NULL,
            timestamp  TEXT NOT NULL,
            FOREIGN KEY (sensor_id) REFERENCES registered_peers(sensor_id)
        )
    """)

    # Attack log
    c.execute("""
        CREATE TABLE IF NOT EXISTS attacks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            type        TEXT NOT NULL,
            description TEXT NOT NULL,
            target      TEXT NOT NULL,
            blocked     INTEGER NOT NULL,
            timestamp   TEXT NOT NULL
        )
    """)

    # VPN metrics
    c.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            latency_ms      REAL NOT NULL,
            cpu_percent     REAL NOT NULL,
            bandwidth_mbps  REAL NOT NULL,
            packets_per_sec REAL NOT NULL,
            vpn_type        TEXT NOT NULL DEFAULT 'wireguard',
            timestamp       TEXT NOT NULL
        )
    """)

    # Rejected attempts log (for the security demo)
    c.execute("""
        CREATE TABLE IF NOT EXISTS rejected_attempts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            sensor_id   TEXT,
            source_ip   TEXT,
            reason      TEXT NOT NULL,
            timestamp   TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()
    print("[DB] SQLite database initialized:", DB_PATH)

init_db()

# ─────────────────────────────────────────────────────────────────────────────
# MODELS
# ─────────────────────────────────────────────────────────────────────────────

class PeerRegister(BaseModel):
    sensor_id:     str   # "IOT-01"
    name:          str   # "Température Bureau"
    allowed_ip:    str   # WireGuard peer IP e.g. "10.0.0.2"
    wg_public_key: str   # WireGuard public key (base64, 44 chars)
    sensor_token:  str   # Secret token the sensor script will send in headers

class SensorEvent(BaseModel):
    sensor_id:  str
    name:       str
    ip:         str
    value:      float
    unit:       str
    status:     str        # "online" | "warning" | "offline"
    vpn_active: bool

class AttackEvent(BaseModel):
    type:        str
    description: str
    target:      str
    blocked:     bool

class MetricsEvent(BaseModel):
    latency_ms:      float
    cpu_percent:     float
    bandwidth_mbps:  float
    packets_per_sec: Optional[float] = 0.0
    vpn_type:        Optional[str]   = "wireguard"

# ─────────────────────────────────────────────────────────────────────────────
# WEBSOCKET MANAGER
# ─────────────────────────────────────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        print(f"[WS] +client — {len(self.active)} connected")

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, data: dict):
        msg = json.dumps(data)
        dead = []
        for ws in self.active:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

manager = ConnectionManager()

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def now() -> str:
    return datetime.now().isoformat(timespec="seconds")

def now_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def verify_admin(request: Request):
    token = request.headers.get("X-Admin-Token", "")
    if token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid admin token")

def get_peer(sensor_id: str):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM registered_peers WHERE sensor_id = ?", (sensor_id,)
    ).fetchone()
    conn.close()
    return row

def log_rejection(sensor_id: str, source_ip: str, reason: str):
    conn = get_db()
    conn.execute(
        "INSERT INTO rejected_attempts (sensor_id, source_ip, reason, timestamp) VALUES (?,?,?,?)",
        (sensor_id, source_ip, reason, now())
    )
    conn.commit()
    conn.close()
    print(f"[REJECTED] {sensor_id} from {source_ip} — {reason}")

# ─────────────────────────────────────────────────────────────────────────────
# PEER MANAGEMENT ENDPOINTS (admin only)
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/peers/register", status_code=201)
async def register_peer(peer: PeerRegister, request: Request):
    """Register a sensor as an allowed peer. Requires X-Admin-Token header."""
    verify_admin(request)

    # Basic WireGuard public key format check (base64, ~44 chars)
    if len(peer.wg_public_key) < 40:
        raise HTTPException(status_code=400, detail="wg_public_key looks invalid (too short)")

    conn = get_db()
    try:
        conn.execute(
            """INSERT OR REPLACE INTO registered_peers
               (sensor_id, name, allowed_ip, wg_public_key, token_hash, created_at)
               VALUES (?,?,?,?,?,?)""",
            (peer.sensor_id, peer.name, peer.allowed_ip,
             peer.wg_public_key, hash_token(peer.sensor_token), now())
        )
        conn.commit()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

    print(f"[PEER] Registered: {peer.sensor_id} ip={peer.allowed_ip} key={peer.wg_public_key[:12]}...")
    return {"status": "registered", "sensor_id": peer.sensor_id}

@app.delete("/api/peers/{sensor_id}")
async def delete_peer(sensor_id: str, request: Request):
    """Remove a peer from the whitelist."""
    verify_admin(request)
    conn = get_db()
    conn.execute("DELETE FROM registered_peers WHERE sensor_id = ?", (sensor_id,))
    conn.commit()
    conn.close()
    return {"status": "removed", "sensor_id": sensor_id}

@app.get("/api/peers")
async def list_peers(request: Request):
    """List all registered peers (admin only)."""
    verify_admin(request)
    conn = get_db()
    rows = conn.execute(
        "SELECT sensor_id, name, allowed_ip, wg_public_key, created_at FROM registered_peers"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# ─────────────────────────────────────────────────────────────────────────────
# WEBSOCKET
# ─────────────────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)

    # Send last state on connect
    conn = get_db()
    sensors_raw = conn.execute(
        """SELECT DISTINCT sensor_id, name, ip, value, unit, status, vpn_active, timestamp
           FROM sensor_readings s1
           WHERE timestamp = (
               SELECT MAX(timestamp) FROM sensor_readings s2
               WHERE s2.sensor_id = s1.sensor_id
           )"""
    ).fetchall()
    attacks_raw = conn.execute(
        "SELECT * FROM attacks ORDER BY id DESC LIMIT 20"
    ).fetchall()
    metrics_raw = conn.execute(
        "SELECT * FROM metrics ORDER BY id DESC LIMIT 30"
    ).fetchall()
    conn.close()

    await websocket.send_text(json.dumps({
        "type": "history",
        "sensors": [dict(r) for r in sensors_raw],
        "attacks": [dict(r) for r in reversed(attacks_raw)],
        "metrics": [dict(r) for r in reversed(metrics_raw)],
    }))

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

# ─────────────────────────────────────────────────────────────────────────────
# SENSOR ENDPOINT — with whitelist check
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/sensor")
async def receive_sensor(event: SensorEvent, request: Request):
    """
    Accept sensor data ONLY from registered peers.
    Sensor script must send:  X-Sensor-Token: <their secret token>
    The IP is extracted from the request and verified against allowed_ip.
    """
    source_ip = request.client.host
    sensor_token = request.headers.get("X-Sensor-Token", "")

    peer = get_peer(event.sensor_id)

    # 1 — sensor_id must be registered
    if not peer:
        log_rejection(event.sensor_id, source_ip, "sensor_id not registered")
        raise HTTPException(status_code=403, detail="Sensor not registered. Register it via the admin panel first.")

    # 2 — token must match
    if hash_token(sensor_token) != peer["token_hash"]:
        log_rejection(event.sensor_id, source_ip, "invalid token")
        raise HTTPException(status_code=403, detail="Invalid sensor token.")

    # 3 — source IP must match allowed_ip (WireGuard peer IP)
    if source_ip != peer["allowed_ip"]:
        log_rejection(event.sensor_id, source_ip,
                      f"IP mismatch: got {source_ip}, expected {peer['allowed_ip']}")
        raise HTTPException(
            status_code=403,
            detail=f"Source IP {source_ip} not allowed. Expected {peer['allowed_ip']}."
        )

    # All checks passed — store and broadcast
    ts = now()
    conn = get_db()
    conn.execute(
        """INSERT INTO sensor_readings
           (sensor_id, name, ip, value, unit, status, vpn_active, timestamp)
           VALUES (?,?,?,?,?,?,?,?)""",
        (event.sensor_id, event.name, event.ip,
         event.value, event.unit, event.status,
         1 if event.vpn_active else 0, ts)
    )
    conn.commit()
    conn.close()

    payload = {
        "type":      "sensor",
        "time":      now_hms(),
        "data":      {**event.dict(), "timestamp": ts}
    }
    await manager.broadcast(payload)
    print(f"[SENSOR] {event.sensor_id} = {event.value}{event.unit} ({event.status}) ✓")
    return {"status": "ok", "broadcast_to": len(manager.active)}

# ─────────────────────────────────────────────────────────────────────────────
# ATTACK ENDPOINT
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/attack")
async def receive_attack(event: AttackEvent, request: Request):
    ts = now()
    conn = get_db()
    conn.execute(
        "INSERT INTO attacks (type, description, target, blocked, timestamp) VALUES (?,?,?,?,?)",
        (event.type, event.description, event.target, 1 if event.blocked else 0, ts)
    )
    conn.commit()
    conn.close()

    payload = {"type": "attack", "time": now_hms(), "data": {**event.dict(), "timestamp": ts}}
    await manager.broadcast(payload)
    print(f"[ATTACK] {event.type} → {event.target} blocked={event.blocked}")
    return {"status": "ok", "broadcast_to": len(manager.active)}

# ─────────────────────────────────────────────────────────────────────────────
# METRICS ENDPOINT
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/api/metrics")
async def receive_metrics(event: MetricsEvent):
    ts = now()
    conn = get_db()
    conn.execute(
        """INSERT INTO metrics
           (latency_ms, cpu_percent, bandwidth_mbps, packets_per_sec, vpn_type, timestamp)
           VALUES (?,?,?,?,?,?)""",
        (event.latency_ms, event.cpu_percent, event.bandwidth_mbps,
         event.packets_per_sec or 0.0, event.vpn_type or "wireguard", ts)
    )
    conn.commit()
    conn.close()

    payload = {"type": "metrics", "time": now_hms(), "data": {**event.dict(), "timestamp": ts}}
    await manager.broadcast(payload)
    print(f"[METRICS] lat={event.latency_ms}ms cpu={event.cpu_percent}% bw={event.bandwidth_mbps}Mbps")
    return {"status": "ok", "broadcast_to": len(manager.active)}

# ─────────────────────────────────────────────────────────────────────────────
# HISTORY / STATUS ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/sensor/{sensor_id}/history")
async def sensor_history(sensor_id: str, limit: int = 100):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM sensor_readings WHERE sensor_id=? ORDER BY id DESC LIMIT ?",
        (sensor_id, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in reversed(rows)]

@app.get("/api/rejections")
async def get_rejections(request: Request, limit: int = 50):
    verify_admin(request)
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM rejected_attempts ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/status")
async def get_status():
    conn = get_db()
    sensors_count  = conn.execute("SELECT COUNT(DISTINCT sensor_id) FROM sensor_readings").fetchone()[0]
    attacks_count  = conn.execute("SELECT COUNT(*) FROM attacks").fetchone()[0]
    metrics_count  = conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]
    peers_count    = conn.execute("SELECT COUNT(*) FROM registered_peers").fetchone()[0]
    rejected_count = conn.execute("SELECT COUNT(*) FROM rejected_attempts").fetchone()[0]
    conn.close()
    return {
        "status":          "running",
        "ws_clients":      len(manager.active),
        "registered_peers": peers_count,
        "sensors_tracked": sensors_count,
        "attacks_logged":  attacks_count,
        "metrics_logged":  metrics_count,
        "rejected_attempts": rejected_count,
    }

@app.get("/api/health")
async def health():
    return {"status": "healthy"}
