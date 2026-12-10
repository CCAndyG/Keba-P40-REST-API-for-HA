# KEBA KeContact P40 REST API für Home Assistant (v2.1.0)
 
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom%20Repository-orange.svg)](https://hacs.xyz/)
[![KEBA OpenAPI](https://img.shields.io/badge/KEBA%20REST%20API-v2%20(rest.app%202.4.1)-0066B3)](#)
 
Lokale Home-Assistant-Integration für die **KEBA KeContact P40** Wallbox über die integrierte **HTTPS REST-API v2** (Standard-Port `8443`) – **100 % lokal ohne Cloud-Abhängigkeit**.
 
Im Gegensatz zu älteren KEBA-Modellen (P20/P30 mit UDP-Protokoll) nutzt die P40 eine moderne REST-API mit JWT-Authentifizierung. Diese Integration macht alle Messwerte, Ladesessions und Steuerfunktionen nahtlos in Home Assistant nutzbar – optimiert für **hohe Verbindungsstabilität** und **Echtzeit-PV-Überschussladen**.
 
---
 
## Highlights & Verbesserungen (v2.1.0)
 
* **Stabile Verbindung & nahtloser Token-Refresh:** Explizites HTTP-Timeout (Standard `8 s`), automatischer Backoff-Retry bei kurzen WLAN-Aussetzern sowie thread-sichere JWT-Verwaltung inklusive preemptiver Token-Erneuerung (`/v2/jwt/refresh`) 90 Sekunden vor Ablauf.
* **Echtzeit-Datenaktualisierung (Adaptives Polling):** Alle 6 API-Bereiche (`wallboxes`, `lmgmt`, `pvstatus`, `rfids`, `sessions`, `hmi`) werden parallel per `asyncio.gather()` abgefragt:
  * **2 s** Command-Burst direkt nach jedem Steuerbefehl (z. B. Stromänderung, Pause, Ladestart)
  * **5 s** während aktiver Ladung (ideal für PV-Überschussregelungen)
  * **10 s** bei angestecktem Fahrzeug im Standby
  * **20 s** im Leerlauf
* **Energy-Dashboard-Schutz:** Bei kurzen Verbindungsabbrüchen liefern Leistungs- und Energiewerte sauber `None` statt falscher `0 kWh`-Sprünge.
* **Ladung unterbrechen (`0 mA`) & fortsetzen:** Pausiert den Ladevorgang weich über `max_available_current = 0 mA`, **ohne die Ladesitzung zu beenden**, und stellt beim Fortsetzen automatisch den zuvor eingestellten Ladestrom wieder her.
* **RFID-Ladestart & HA-Bezeichnungen (Nutzerhilfe):** Liest freigegebene RFID-Tokens (`GET /v2/rfids`) aus und lässt optionale Klartextnamen (z. B. `Firmenladen`, `Privat`, Fahrzeugmodell) **ausschließlich lokal in Home Assistant** hinterlegen – **ohne schreibenden Zugriff auf die Wallbox**, damit Anbieter-/Backend-Abfragen unberührt bleiben.
* **Live-Session-Energie:** Zeigt die geladene Energie der laufenden Sitzung auch dann alle 5 Sekunden live an, wenn die KEBA-Firmware `energyConsumedInKwh` erst beim Beenden der Sitzung befüllt (automatische Live-Differenz `Zählerstand - startingMeterValue`).
 
---
 
## Voraussetzungen
 
1. **KEBA KeContact P40** im lokalen Netzwerk (LAN/WLAN) mit fester IP-Adresse oder lokalem Hostnamen.
2. **Aktivierte lokale REST-API** in der KEBA Web-UI / KEBA eMobility App (Standard-Port `8443`) sowie ein angelegter REST-API-Benutzer (Benutzername & Passwort).
3. **Home Assistant** `2024.x` oder neuer.
 
---
 
## Installation
 
### Option 1: Über HACS (empfohlen)
 
1. In Home Assistant **HACS → Integrationen** öffnen.
2. Oben rechts auf das Drei-Punkte-Menü → **Benutzerdefinierte Repositories** klicken.
3. Repository-URL `https://github.com/CCAndyG/Keba-P40-REST-API-for-HA` einfügen und Kategorie **Integration** wählen.
4. **Keba P40 REST API** installieren und Home Assistant neu starten.
 
### Option 2: Manuelle Installation (oder Update von v1.x)
 
1. Das Repository herunterladen und den Ordner `custom_components/keba_p40/` in deinen Home-Assistant-Konfigurationsordner unter `/config/custom_components/keba_p40/` kopieren (bestehende Dateien überschreiben).
2. Home Assistant neu starten (**Einstellungen → System → Neu starten**).
   > **Update-Hinweis:** Alle bestehenden `unique_id`s sind zu `v1.2.3` abwärtskompatibel – deine Energy-Dashboard-Statistiken und bestehenden Automationen bleiben vollständig erhalten.
 
---
 
## Einrichtung in Home Assistant
 
1. **Einstellungen → Geräte & Dienste → Integration hinzufügen**
2. Nach **KEBA P40** suchen.
3. IP-Adresse/Hostname, REST-API-Benutzername, Passwort und Port (Standard `8443`) eingeben.
4. Bei Passwortänderungen greift automatisch der integrierte **Reauth-Dialog** ohne Datenverlust.
 
---
 
## So funktioniert die Integration im Alltag (Überblick & Screenshots)
 
### 1. Steuerung (Laden, 0-mA-Pause, Phasen, PV & RFID)
 
![Steuerung](docs/images/steuerung.png)
 
* **Laden starten / Laden stoppen:** Startet oder beendet eine Ladesitzung auf der Wallbox. Wurde im Dropdown **Wallbox RFID-Token** (oder im Textfeld **Wallbox Benutzerdefinierte RFID-ID**) eine ID gewählt, wird diese beim Start direkt mit übergeben (`?id=<RFID>`).
* **Ladung unterbrechen (0 mA) / Ladung fortsetzen:** Perfekt für PV-Überschuss-Steuerungen (z. B. mit *evcc* oder eigenen HA-Automationen): Statt die Session komplett abzubrechen, setzt **0 mA** den angebotenen Ladestrom (`max_available_current`) auf `0`. Ein Klick auf **Ladung fortsetzen** stellt automatisch wieder den vorher genutzten Stromwert her (z. B. `13.500 mA` = `13,5 A`).
* **PV-Boost starten (30 min):** Aktiviert den KEBA-internen PV-Boost für 30 Minuten.
* **Stecker entriegeln:** Entriegelt das angeschlossene Typ-2-Ladekabel direkt über die API.
* **Wallbox Maximalstrom:** Schieberegler von `0` bis `16.000 mA` (11 kW) bzw. `32.000 mA` (22 kW, in den Optionen umschaltbar).
* **Wallbox Phasen:** Umschaltung zwischen **1-phasig** (ab ca. 1,4 kW PV-Überschuss) und **3-phasig** (ab ca. 4,2 kW).
* **Wallbox PV-Überschussladen:** Schaltet den KEBA-internen PV-Modus (`pv_enable`) ein oder aus.
* **Wallbox RFID-Token:** Zeigt alle von der Wallbox gemeldeten RFID-Karten – inklusive deines in Home Assistant hinterlegten Klartextnamens (z. B. `Firmenladen (<ID>)`).
 
---
 
### 2. Sensoren & Session-Auswertung
 
![Sensoren](docs/images/sensoren.png)
 
* **Leistung & Energie:** `Wallbox Leistung` (kW), `Wallbox Energie` (Gesamtzähler in kWh als `TOTAL_INCREASING` für das HA Energy Dashboard), `Wallbox Leistungsfaktor` (%) und `Wallbox Stromvorgabe (PWM)` (zeigt bei `0 mA`-Pause sofort `0,0 A`).
* **Phasen-Messwerte:** Einzelne Live-Werte für **Spannung (V)** und **Strom (A)** auf `L1`, `L2` und `L3` sowie `Wallbox Status` (`IDLE`, `READY_FOR_CHARGING`, `CHARGING`, `SUSPENDED`, …) und `Wallbox PV Status`.
* **Ladesitzungs-Sensoren (`/v2/sessions`):**
  * `Wallbox Session-Dauer` (Minuten)
  * `Wallbox Session-Energie` (kWh – aktualisiert sich während aktiver Ladung live über den Zählerstand und übernimmt am Ende den finalen Session-Wert)
  * `Wallbox Session-RFID` (verwendete Token-ID mit Zusatzattributen wie `session_status` und `termination_reason`)
  * `Wallbox Session-Fahrzeug / Name` (übersetzt die Session-RFID automatisch in deine verständliche HA-Bezeichnung wie z. B. `Firmenladen`)
* **Binärsensoren:** `Fahrzeug verbunden`, `Ladesitzung aktiv`, `Wallbox lädt`.
 
---
 
### 3. Konfiguration & Diagnose
 
![Konfiguration und Diagnose](docs/images/konfiguration-diagnose.png)
 
* **Konfiguration:**
  * `Wallbox Kabel dauerhaft verriegeln`: Hält das Ladekabel bei Bedarf dauerhaft am Ladepunkt verriegelt.
  * `Wallbox LED-Helligkeit`: Regelt die LED-Leiste der KEBA P40 stufenlos von `0 %` bis `100 %`.
* **Diagnose:**
  * `Wallbox API erreichbar`, `Wallbox API-Latenz` (ms), `Wallbox Polling-Intervall` (s – zeigt dynamisch `2 s`, `5 s`, `10 s` oder `20 s`), `Wallbox Fehlercode`, `Wallbox Seriennummer`, `Wallbox Temperatur` (°C) und `Wallbox X2-Kontakt aktiv`.
 
---
 
### 4. Optionen, Echtzeit-Tuning & HA-RFID-Bezeichnungen
 
![Optionen](docs/images/optionen.png)
 
Unter **Einstellungen → Geräte & Dienste → KEBA P40 → Konfigurieren** lassen sich alle Parameter jederzeit ohne Neustart anpassen:
 
* **Abfrageintervall beim Laden / im Leerlauf:** Standard `5 s` aktiv / `20 s` Leerlauf (einstellbar `2–30 s` bzw. `5–120 s`).
* **HTTP-Timeout pro Anfrage:** Standard `8 s` (verhindert blockierte Update-Zyklen).
* **Maximaler Ladestrom der Wallbox:** Umschaltbar zwischen **16 A (11 kW)** und **32 A (22 kW)**.
* **REST-API-Port & Standard-RFID-Token-ID:** Fallback-Port und optionale Standard-RFID-ID für Automationen.
* **RFID-Namen / Fahrzeuge:** Einfache Zuordnung im Format `ID1=Firmenladen, ID2=Privat`.
  > **Wichtig:** Diese Bezeichnungen werden **ausschließlich lokal in Home Assistant** als Nutzerhilfe gespeichert. Es erfolgt **keinerlei Schreibzugriff (`PUT`)** auf die RFID-Verwaltung der Wallbox, sodass bestehende Anbieter- oder Backend-Abfragen (z. B. beim Dienstwagenladen) unberührt bleiben.
 
---
 
## Home Assistant Services (für Automationen)
 
Alle Steuerfunktionen stehen zusätzlich als Home-Assistant-Dienste zur Verfügung:
 
| Dienst | Beschreibung | Optionale Parameter |
| --- | --- | --- |
| `keba_p40.start_charging` | Startet Ladevorgang (optional mit RFID-ID) | `rfid_tag`, `entry_id` |
| `keba_p40.stop_charging` | Beendet den laufenden Ladevorgang | `entry_id` |
| `keba_p40.pause_charging` | Unterbricht Ladung weich (`0 mA`) | `entry_id` |
| `keba_p40.resume_charging` | Setzt Ladung mit vorigem/neuem Strom fort | `current_ma`, `entry_id` |
| `keba_p40.pv_boost` | Startet PV-Boost für X Sekunden (`0` = Aus) | `duration`, `entry_id` |
| `keba_p40.unlock_connector` | Entriegelt das Typ-2-Ladekabel | `entry_id` |
 
---
 
## Fehlerbehebung
 
* **Verbindung schlägt fehl (`cannot_connect`):** Prüfen, ob in der KEBA Web-UI die lokale REST-API aktiviert ist, Port `8443` im Heimnetz erreichbar ist und die Wallbox eine statische IP hat.
* **Anmeldung fehlgeschlagen (`invalid_auth`):** Zugangsdaten des lokalen REST-API-Benutzers prüfen; falls das Passwort auf der Wallbox geändert wurde, einfach den Reauth-Hinweis in Home Assistant bestätigen.
* **Session-Energie in laufender Ladung:** Die Wallbox aktualisiert `energyConsumedInKwh` je nach Firmware/Abrechnungsmodus teils erst bei Session-Ende – ab `v2.1.0` berechnet der Sensor während des Ladevorgangs automatisch den Live-Wert aus `meterValue - startingMeterValue`.
 
