# 🛡️ IoT VPN Shield — RSSP 2026
**ENSA Marrakech — Sécurisation IoT par WireGuard VPN**

---

## Architecture réelle

```
[VM Capteurs — votre coéquipier]
  └─ python iot_sender.py
       └─ POST http://<IP_SAAD>:8000/api/sensor
            Header: X-Sensor-Token: <token_secret>
            ← trafic chiffré par WireGuard ←

[Votre machine — Saad]
  ├─ uvicorn main:app --host 0.0.0.0 --port 8000
  ├─ iot_shield.db  (SQLite — persistance)
  └─ index.html     (Dashboard + Admin panel)

[VM VPN — votre coéquipier]
  └─ WireGuard wg0 — chiffre tout le trafic entre VMs

[VM Kali]
  └─ python kali_sender.py — simule les attaques
```

### Flux de sécurité

```
Capteur envoie → FastAPI vérifie 3 choses:
  1. sensor_id est enregistré dans la DB
  2. X-Sensor-Token correspond au hash stocké
  3. IP source = IP WireGuard enregistrée

Si OK  → données acceptées, broadcast WebSocket, stockage SQLite
Si KO  → HTTP 403, tentative loggée dans rejected_attempts
```

---

## Installation (machine Saad — serveur)

```bash
git clone https://github.com/saad8-byte/Projet-Reseau.git
cd Projet-Reseau

pip install -r requirements.txt

# (Optionnel) Changer le token admin:
export ADMIN_TOKEN=monTokenAdmin2026

uvicorn main:app --host 0.0.0.0 --port 8000
```

Dashboard : **http://localhost:8000** (ou remplacer localhost par l'IP)

---

## Workflow d'enregistrement d'un capteur (OBLIGATOIRE)

Avant que `iot_sender.py` puisse envoyer des données, le capteur doit être enregistré.

### Étape 1 — Sur la VM capteur : générer la clé WireGuard

```bash
wg genkey | tee privatekey | wg pubkey
# → affiche la clé publique (44 chars base64)
# Exemple: wKv2yMR+q1J7…==
```

### Étape 2 — Dans le dashboard (onglet ⚙ Admin)

1. Entrer le **token admin** (défaut: `rssp2026admin`)
2. Remplir le formulaire :
   - **Sensor ID** : `IOT-01` (doit correspondre au script)
   - **Nom** : `Température Bureau`
   - **IP WireGuard** : IP que la VM aura dans le tunnel (ex: `10.0.0.2`)
   - **Token secret** : cliquer "Générer token aléatoire" ou en inventer un
   - **Clé publique WireGuard** : coller celle de l'Étape 1
3. Cliquer **Enregistrer le pair**

### Étape 3 — Sur la VM capteur : config.json

```json
{
  "API_URL": "http://<IP_SAAD>:8000",
  "SENSOR_TOKEN": "<le token secret de l'Étape 2>"
}
```

### Étape 4 — Lancer le capteur

```bash
python iot_sender.py
```

Si tout est correct : `[✓] IOT-01 = 23.4 °C (online)`  
Si rejeté : `[✗] IOT-01 REJECTED: Sensor not registered`

---

## Lancer les autres VMs

### VM Monitoring (métriques VPN)
```bash
cp config.example.json config.json
# Éditer API_URL
python monitoring_sender.py
# Choisir: 1) wireguard
```

### VM Kali (attaques)
```bash
cp config.example.json config.json
# Éditer API_URL
python kali_sender.py
```

---

## Pourquoi SQLite ?

L'ancienne version perdait toutes les données à chaque redémarrage du serveur (stockage en mémoire Python). Maintenant :

- `iot_shield.db` persiste entre les redémarrages
- Historique des capteurs, attaques, métriques, et tentatives rejetées
- Pas de serveur séparé — SQLite est intégré à Python
- 4 tables : `registered_peers`, `sensor_readings`, `attacks`, `metrics`, `rejected_attempts`

---

## API Endpoints

| Méthode | Endpoint | Auth | Description |
|---------|----------|------|-------------|
| POST | `/api/sensor` | `X-Sensor-Token` | Données capteur (vérifie whitelist) |
| POST | `/api/attack` | — | Log d'attaque Kali |
| POST | `/api/metrics` | — | Métriques VPN |
| POST | `/api/peers/register` | `X-Admin-Token` | Enregistrer un capteur |
| DELETE | `/api/peers/{id}` | `X-Admin-Token` | Supprimer un capteur |
| GET | `/api/peers` | `X-Admin-Token` | Lister les capteurs |
| GET | `/api/rejections` | `X-Admin-Token` | Voir tentatives rejetées |
| GET | `/api/status` | — | Status API |
| WS | `/ws` | — | WebSocket temps réel |

---

## Structure des fichiers

```
Projet-Reseau/
├── main.py                # FastAPI + SQLite backend
├── index.html             # Dashboard + Admin panel
├── iot_sender.py          # Script VM capteurs
├── monitoring_sender.py   # Script VM monitoring VPN
├── kali_sender.py         # Script VM Kali
├── config.example.json    # Template config
├── requirements.txt       # Dépendances Python
├── iot_shield.db          # SQLite DB (créée au démarrage, dans .gitignore)
└── README.md
```

---

## Checklist avant présentation

- [ ] `uvicorn main:app --host 0.0.0.0 --port 8000` tourne
- [ ] WireGuard configuré entre toutes les VMs
- [ ] Chaque capteur enregistré via l'Admin panel (clé WG + IP + token)
- [ ] `iot_sender.py` envoie des données ✓
- [ ] `monitoring_sender.py` envoie des métriques ✓
- [ ] `kali_sender.py` prêt pour la démo ✓
- [ ] Dashboard accessible et données visibles en temps réel

---

**Made with ❤️ for RSSP 2026 — ENSA Marrakech**
