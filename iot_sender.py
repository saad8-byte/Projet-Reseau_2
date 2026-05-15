# ─────────────────────────────────────────────────────────────────────────────
# IoT Sensor Sender — sends data to the FastAPI backend
# This machine must be registered in the admin panel first!
#
# Usage:
#   1. Copy config.example.json → config.json
#   2. Fill in API_URL and SENSOR_TOKEN (get token from whoever ran the admin panel)
#   3. python iot_sender.py
# ─────────────────────────────────────────────────────────────────────────────

import requests, time, random, math, os, sys, json

CONFIG_FILE = "config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    print(f"[!] {CONFIG_FILE} not found. Copy config.example.json → config.json and fill it in.")
    sys.exit(1)

config      = load_config()
API_URL     = config.get("API_URL", "http://192.168.1.50:8000")
SENSOR_TOKEN = config.get("SENSOR_TOKEN", "")   # Must match what was registered in the admin panel

if not SENSOR_TOKEN:
    print("[!] SENSOR_TOKEN is empty in config.json — the server will reject all requests.")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# SENSORS — edit these IDs/IPs to match what you registered in the admin panel
# ─────────────────────────────────────────────────────────────────────────────

SENSORS = [
    {"id": "IOT-01", "name": "Température Bureau",     "ip": "10.0.0.2", "base": 23.0,  "unit": "°C",  "noise": 0.5},
    {"id": "IOT-02", "name": "Humidité Salle Srv",     "ip": "10.0.0.2", "base": 58.0,  "unit": "%",   "noise": 1.0},
    {"id": "IOT-03", "name": "Pression Atmosphérique", "ip": "10.0.0.2", "base": 1013,  "unit": "hPa", "noise": 0.5},
    {"id": "IOT-04", "name": "CO2 Laboratoire",        "ip": "10.0.0.2", "base": 412,   "unit": "ppm", "noise": 5.0},
    {"id": "IOT-05", "name": "Luminosité Extérieure",  "ip": "10.0.0.2", "base": 8340,  "unit": "lux", "noise": 100},
    {"id": "IOT-06", "name": "Vibration Machine",      "ip": "10.0.0.2", "base": 0.02,  "unit": "g",   "noise": 0.002},
]

HEADERS = {"X-Sensor-Token": SENSOR_TOKEN}

# ─────────────────────────────────────────────────────────────────────────────
# CONNECTION TEST
# ─────────────────────────────────────────────────────────────────────────────

def test_connection():
    print(f"[*] Connecting to {API_URL}/api/status ...")
    try:
        r = requests.get(f"{API_URL}/api/status", timeout=5)
        data = r.json()
        print(f"[✓] API online — {data['registered_peers']} peer(s) registered, {data['ws_clients']} dashboard client(s)")
        return True
    except Exception as e:
        print(f"[✗] Cannot reach API: {e}")
        return False

# ─────────────────────────────────────────────────────────────────────────────
# SEND ONE READING
# ─────────────────────────────────────────────────────────────────────────────

def send_sensor(sensor, value, status="online"):
    try:
        r = requests.post(
            f"{API_URL}/api/sensor",
            json={
                "sensor_id":  sensor["id"],
                "name":       sensor["name"],
                "ip":         sensor["ip"],
                "value":      round(value, 3),
                "unit":       sensor["unit"],
                "status":     status,
                "vpn_active": True,
            },
            headers=HEADERS,
            timeout=3,
        )
        if r.status_code == 200:
            print(f"  [✓] {sensor['id']} = {round(value,3)} {sensor['unit']} ({status})")
        elif r.status_code == 403:
            print(f"  [✗] {sensor['id']} REJECTED by server: {r.json().get('detail')}")
            print("       → Make sure this sensor_id + IP + token are registered in the admin panel.")
        else:
            print(f"  [!] {sensor['id']} HTTP {r.status_code}: {r.text}")
    except Exception as e:
        print(f"  [✗] {sensor['id']} — {e}")

# ─────────────────────────────────────────────────────────────────────────────
# MAIN LOOP
# ─────────────────────────────────────────────────────────────────────────────

print("=" * 55)
print("  IoT Sensor Sender — RSSP VPN Shield v2")
print("=" * 55)
print(f"  API:   {API_URL}")
print(f"  Token: {SENSOR_TOKEN[:6]}{'*' * (len(SENSOR_TOKEN)-6)}")
print()

if not test_connection():
    sys.exit(1)

print(f"\n[*] Sending {len(SENSORS)} sensor(s) every 2s — Ctrl+C to stop\n")

t = 0
while True:
    print(f"── Cycle {t+1} {'─'*35}")
    for s in SENSORS:
        val = (
            s["base"]
            + math.sin(t * 0.1) * s["noise"]
            + random.uniform(-s["noise"] * 0.3, s["noise"] * 0.3)
        )
        status = "online"
        if s["id"] == "IOT-04" and val > 450:
            status = "warning"
        send_sensor(s, val, status)
    t += 1
    time.sleep(2)
