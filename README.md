# HA Print Center

**English | [Deutsch](#deutsch)**

A local-first Home Assistant workshop dashboard and print ledger for 3D printers, inspired by a real Bambu Lab A1 / AMS Lite workflow. The aim is to make the cost of each print and multi-plate project understandable without sending print data to an outside service.

**Version 0.1.0 — early public preview.** The Python core is tested with fictional data; the generalized Home Assistant package has not yet been hardware-tested as a whole. Feedback and reproducible bug reports are welcome. This is a manually installed HA package, not an official Bambu Lab, Shelly, or Home Assistant integration and not a HACS custom integration.

## Features

- Print ledger: records start, finish, failed and incomplete jobs from printer status.
- Material estimates from slicer-reported grams, either with a manual mixed price or automatic single-spool AMS identification.
- Real measured print-period energy from a dedicated cumulative kWh sensor (e.g. a Shelly energy meter).
- Per-plate cost, illustrative suggested price and grouping of plates by project name; preparation cost is charged once per group. These are quotes, not recorded sales.
- Local filament inventory with spool IDs, material, color, price, remaining weight, and shelf/AMS assignment.
- Workshop, filament, history, basic maintenance-hours and statistics views using standard Lovelace cards.
- SQLite storage and Python standard library only. No account, telemetry, remote API, or subscription in this code.

## Requirements

- Home Assistant with YAML packages, shell commands, command-line sensors and Python 3 available to the HA process.
- A configured printer integration exposing task status, task name, start time, print weight and elapsed hours. A Bambu Lab integration is one possible source.
- A dedicated cumulative energy sensor in **kWh** for accurate electricity costs.
- Optional: printer progress, lifetime hours, four AMS slot sensors with a boolean `active` attribute. Automatic one-color assignment needs these slots configured.
- Make a full Home Assistant backup before installing. Use a recent HA release; entity behavior varies by printer integration.

## Installation

1. Download the source from GitHub (Code → Download ZIP).
2. Copy `ha_print_center.py` to `/config/ha_print_center.py` and `ha_print_center.yaml` to `/config/packages/ha_print_center.yaml`. Do not copy any personal data or private HA configuration to GitHub.
3. If packages are not enabled, add the following under your existing `homeassistant:` key in `configuration.yaml` (do not duplicate or overwrite an existing key):

   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```

   If you already manage packages individually, add `ha_print_center: !include packages/ha_print_center.yaml` beneath your existing packages mapping instead.
4. In the **local copy** of `ha_print_center.yaml`, replace each example entity ID with its real entity ID from Developer Tools → States:

   | Placeholder | Required value |
   |---|---|
   | `sensor.example_printer_status` | `running`, `finish`, `failed` (adapt trigger logic if your integration differs) |
   | `sensor.example_printer_task` | Model or task name |
   | `sensor.example_printer_start` | ISO date/time for the print start |
   | `sensor.example_printer_elapsed_hours` | elapsed time in hours, including fractions |
   | `sensor.example_printer_grams` | estimated material including waste, in grams |
   | `sensor.example_printer_energy_kwh` | dedicated cumulative energy in kWh, not W or Wh |
   | `sensor.example_printer_progress` | optional percent |
   | `sensor.example_printer_total_hours` | optional lifetime hours |
   | `sensor.example_ams_slot_1` through `_4` | optional slot sensors with a boolean active attribute |

   If elapsed time is reported in minutes, energy in Wh, or status values differ, create matching template sensors or adapt the mappings. Do not use a whole-room meter unless you accept other devices' consumption being attributed to the print.
5. Check configuration under Developer Tools → YAML and restart Home Assistant. Review Logs for errors; verify that `sensor.ha_print_center_data` is available. If HA has assigned a suffix to any generated entity ID, adjust the corresponding references in the package and dashboard.
6. Create a new dashboard, edit it and paste the contents of `dashboard.yaml` in its raw configuration editor. This does not require replacing any existing dashboard.
7. Enter your electricity tariff (€/kWh), filament price (€/kg) and any extras. Use manual pricing (`Manuell`) first. For automatic single-color pricing, enter spool records and assign AMS positions 1–4, then choose `Automatisch (einfarbig)`.

### Operation

- Before starting a print, optionally set project and plate. Give each physical project a unique name so unrelated prints are not grouped; leave project blank for individual prints. Clear the helpers for the next unrelated job.
- For a spool: enter a unique ID, name, material, six-digit hex color (without the # is fine), estimated remaining weight and price per kg. Slot 0 means shelf; 1–4 mean AMS. Click Save spool. Reuse an ID to correct its record. Assigning a slot moves any previously assigned spool to the shelf.
- Inventory weights are deliberately **manual estimates**. No automatic debit is made using slicer estimates. Automatic material pricing only supports one observed AMS slot. For multicolor prints choose manual pricing and enter a weighted mixed €/kg estimate.
- The example pricing defaults in `ha_print_center.py` are generic, not personal rates: €0.25 machine cost/hour, €0.35 care/hour, €2 preparation (€4 when material costs at least €6), 20% markup on material + electricity + machine. Edit these constants before using them commercially. Additional costs are per plate. Calculations exclude taxes and do not represent actual profit. Existing records keep recorded plate values; grouped quotes recalculate with current group constants.
- Missing energy or material data, failed jobs, or prints first detected late leave the suggested price open rather than inventing a value. A grouped quote only describes known completed plates, not whether all expected plates have been printed.

### Privacy and storage

All job and spool data stays in `/config/ha_print_center.sqlite3` on your own HA installation. The public source contains no seeded print records or real device IDs. Do not commit the database, HA backup, secrets, device IDs, screenshots with identifying details, or actual history. Back up the database locally (use a consistent SQLite backup or stop writes first). Local HA access controls still apply. This software contains no cloud request or remote image download.

### Testing

From the repository folder:

```bash
python3 -m unittest -v
```

The tests use temporary SQLite files and fictional print data. Hardware behavior should be verified with a small test print after installation.

### Roadmap

- Test on additional printer and AMS variants; validate the package on real installations.
- More accurate per-color consumption using measured or trustworthy per-spool data.
- Optional Spoolman adapter, dryer tracking, local print thumbnails and richer inventory UI.
- Translation and configuration improvements.

Contributions: open an issue for reproducible problems or submit a pull request with tests. Remove private data from logs and screenshots before sharing. This project is independent and not affiliated with any printer or energy-meter manufacturer. See LICENSE.

## Deutsch

HA Print Center ist eine lokale 3D-Druckzentrale für Home Assistant. Sie verbindet Druckaufträge, Filamentlager, gemessenen Stromverbrauch, Kosten, Verkaufspreisvorschläge, Wartungsstunden und Projektübersichten. Der öffentliche Stand 0.1.0 ist eine **frühe Testversion**, kein fertiges HACS-Add-on.

### Installation

1. Repository als ZIP herunterladen; zuerst eine Sicherung deines Home Assistant erstellen.
2. `ha_print_center.py` nach `/config/` und `ha_print_center.yaml` nach `/config/packages/` kopieren. Packages aktivieren bzw. in die vorhandene Package-Liste eintragen (siehe englische Anleitung).
3. In der **lokalen** YAML die Platzhalter `sensor.example_...` durch die eigenen Entitäten ersetzen. Statuswerte müssen `running`, `finish` bzw. `failed` lauten; Druckzeit in Stunden, Gewicht in Gramm, Gesamtenergiezähler in kWh. Bei abweichenden Werten passende Template-Sensoren erstellen. Die vier AMS-Entitäten sind optional.
4. Konfiguration prüfen und neu starten. Ein neues Dashboard erstellen und den Inhalt von `dashboard.yaml` im RAW-Konfigurationseditor einfügen. Vorhandene Dashboards und private Daten bleiben unverändert.
5. Strompreis und Materialpreis einstellen. Für den ersten Test manuelle Materialzuordnung wählen und einen kleinen Testdruck starten.
6. Filamentrollen mit einer eindeutigen ID, Bezeichnung, Material, Farbe, Restgewicht und Preis je kg speichern. Lagerplatz 0 bedeutet Regal; 1 bis 4 sind die AMS-Slots. Restgewicht wird bewusst manuell gepflegt. Automatik setzt einen eindeutig erkannten AMS-Platz voraus; bei Mehrfarbdrucken manuell einen Mischpreis einstellen.

Pro Projekt einen eindeutigen Projektnamen für zusammengehörige Platten verwenden; für Einzeldrucke leer lassen. Die Kalkulation ist ein Vorschlag mit neutralen Beispielpreisen (siehe oben), kein tatsächlicher Umsatz. Fehlende Messwerte lassen den Preis offen. Die Datenbank liegt nur lokal. Bitte keine persönlichen Daten, echten Gerätekennungen, Sicherungen oder Zugangsdaten veröffentlichen.

**Tests:** `python3 -m unittest -v`. Die Tests prüfen die Python-Logik mit erfundenen Daten, keine garantierte Kompatibilität mit allen HA-Systemen. Fragen und Verbesserungsvorschläge sind willkommen.

### Documentation

- [Home Assistant configuration packages](https://www.home-assistant.io/docs/configuration/packages/)
- [Command line integration](https://www.home-assistant.io/integrations/command_line/)
- [Shell command integration](https://www.home-assistant.io/integrations/shell_command/)
