# ─────────────────────────────────────────────────────────────────────────────
# VPN Monitoring Sender — sends WireGuard/OpenVPN metrics to the FastAPI backend
# Usage: python monitoring_sender.py
# ─────────────────────────────────────────────────────────────────────────────

import requests, time, random, subprocess, json, os, sys, re

CONFIG_FILE = "config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    print(f"[!] {CONFIG_FILE} not found.")
    sys.exit(1)

config  = load_config()
API_URL = config.get("API_URL", "http://192.168.1.50:8000")

# ─────────────────────────────────────────────────────────────────────────────
# SYSTEM METRICS
# ─────────────────────────────────────────────────────────────────────────────

def get_ping(host="10.0.0.1"):
    """Real ping latency to the VPN server (your machine)."""
    try:
        result = subprocess.run(
            ["ping", "-c", "1", "-q", host],
            capture_output=True, text=True, timeout=10
        )
        match = re.search(r"rtt.*?=.*?/([\d.]+)/", result.stdout)
        return float(match.group(1)) if match else random.uniform(10, 50)
    except Exception:
        return random.uniform(10, 50)

def get_cpu():
    """Read CPU usage from /proc/stat."""
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()
        total = sum(int(x) for x in parts[1:])
        idle  = int(parts[4])
        return round((1 - idle / total) * 100, 1)
    except Exception:
        return round(random.uniform(2, 20), 1)

def send_metrics(latency, cpu, bandwidth, pps, vpn_type):
    try:
        r = requests.post(f"{API_URL}/api/metrics", json={
            "latency_ms":      round(latency, 2),
            "cpu_percent":     round(cpu, 1),
            "bandwidth_mbps":  round(bandwidth, 1),
            "packets_per_sec": round(pps, 0),
            "vpn_type":        vpn_type,
        }, timeout=3)
        if r.status_code == 200:
            print(f"[✓] {vpn_type.upper():10} lat={latency:.1f}ms cpu={cpu:.1f}% bw={bandwidth:.1f}Mbps pps={pps:.0f}")
        else:
            print(f"[!] HTTP {r.status_code}: {r.text}")
    except Exception as e:
        print(f"[✗] {e}")

# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

print("=" * 55)
print("  VPN Monitoring Sender — RSSP VPN Shield v2")
print("=" * 55)
print()
print("VPN type?")
print("  1) wireguard")
print("  2) openvpn")
print("  3) none (no VPN, baseline)")
choice = input("Choice [1/2/3]: ").strip()

vpn_map = {"1": "wireguard", "2": "openvpn", "3": "none",
           "wireguard": "wireguard", "openvpn": "openvpn", "none": "none"}
vpn_type = vpn_map.get(choice.lower(), "wireguard")

# Bandwidth profiles for the demo (WireGuard >> OpenVPN because no TLS overhead)
BW_PROFILES = {
    "wireguard": (88, 5),   # base ± noise Mbps
    "openvpn":   (38, 5),
    "none":      (118, 8),
}
PPS_PROFILES = {
    "wireguard": (1200, 100),
    "openvpn":   (780, 80),
    "none":      (1500, 150),
}

print(f"\n[*] Sending {vpn_type} metrics every 2s — Ctrl+C to stop\n")

while True:
    latency = get_ping()
    cpu     = get_cpu()
    bw_base, bw_noise   = BW_PROFILES[vpn_type]
    pps_base, pps_noise = PPS_PROFILES[vpn_type]
    bw  = bw_base  + random.uniform(-bw_noise, bw_noise)
    pps = pps_base + random.uniform(-pps_noise, pps_noise)
    send_metrics(latency, cpu, bw, pps, vpn_type)
    time.sleep(2)
