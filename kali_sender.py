# ─────────────────────────────────────────────────────────────────────────────
# Kali Attack Sender — simulates attacks and reports them to the dashboard
# Usage: python kali_sender.py
# ─────────────────────────────────────────────────────────────────────────────

import requests, time, random, json, os, sys

CONFIG_FILE = "config.json"

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    print(f"[!] {CONFIG_FILE} not found.")
    sys.exit(1)

config  = load_config()
API_URL = config.get("API_URL", "http://192.168.1.50:8000")

ATTACK_TEMPLATES = {
    "1": {
        "type": "NMAP",
        "description": "Scan réseau complet — découverte d'hôtes et ports ouverts",
        "target": "10.0.0.0/24",
        "blocked": True,
    },
    "2": {
        "type": "ARP",
        "description": "ARP Spoofing — tentative d'interception trafic LAN",
        "target": "10.0.0.1",
        "blocked": True,
    },
    "3": {
        "type": "DOS",
        "description": "Flood UDP — saturation de bande passante",
        "target": "10.0.0.1",
        "blocked": True,
    },
    "4": {
        "type": "WSHARK",
        "description": "Wireshark — capture passive du trafic chiffré WireGuard",
        "target": "wg0 interface",
        "blocked": True,  # WireGuard is encrypted, nothing to see
    },
    "5": {
        "type": "MITM",
        "description": "Man-in-the-Middle — tentative d'injection de paquets",
        "target": "10.0.0.2",
        "blocked": True,
    },
}

def send_attack(attack: dict):
    try:
        r = requests.post(f"{API_URL}/api/attack", json=attack, timeout=3)
        if r.status_code == 200:
            status = "🛡 BLOQUÉ" if attack["blocked"] else "⚠ PASSÉ"
            print(f"  [✓] {attack['type']:8} → {attack['target']} {status}")
        else:
            print(f"  [!] HTTP {r.status_code}: {r.text}")
    except Exception as e:
        print(f"  [✗] {e}")

print("=" * 55)
print("  Kali Attack Sender — RSSP VPN Shield v2")
print("=" * 55)
print(f"  API: {API_URL}")
print()

while True:
    print("Choisir une attaque:")
    print("  1) Nmap Scan")
    print("  2) ARP Spoofing")
    print("  3) DoS UDP Flood")
    print("  4) Wireshark Capture")
    print("  5) MITM Injection")
    print("  6) Séquence complète (toutes les attaques)")
    print("  0) Quitter")
    print()
    choice = input("Choix: ").strip()

    if choice == "0":
        print("Bye!")
        sys.exit(0)
    elif choice == "6":
        print("\n[*] Lancement séquence complète...\n")
        for key, attack in ATTACK_TEMPLATES.items():
            print(f"  Attack: {attack['type']}")
            send_attack(attack)
            time.sleep(1.5)
        print("\n[✓] Séquence terminée.\n")
    elif choice in ATTACK_TEMPLATES:
        attack = ATTACK_TEMPLATES[choice]
        print()
        # Allow overriding blocked for demo (show unprotected scenario)
        blocked_input = input(f"  VPN actif (attaque bloquée)? [Y/n]: ").strip().lower()
        attack = dict(attack)
        attack["blocked"] = blocked_input != "n"
        send_attack(attack)
        print()
    else:
        print("  Choix invalide.\n")
