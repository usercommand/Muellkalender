#!/usr/bin/env python3
"""
Müllabfuhr-Kalender: lädt die mymuell-Rohdaten und erzeugt muellabfuhr.ics

- Termin vom Vortag 18:00 bis Abholtag 06:00 (Europe/Berlin)
- als "frei" markiert, Benachrichtigung zum Terminbeginn
- feste UIDs (Abfallart + Datum) -> beim Aktualisieren keine Duplikate
- Bei Fehlern (Server weg, leere Daten) wird NICHTS überschrieben.
Nur Python-Standardbibliothek, keine Installation nötig.
"""
import json
import os
import re
import sys
import time as _time
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

# ===== Einstellungen =====
# Die Daten-URL (enthält Stadt- und Gebietsnummer) kommt aus einem GitHub-Geheimnis
# namens MUELL_URL und steht bewusst nicht im Code. Lokal zum Testen: MUELL_URL setzen.
URL = os.environ.get("MUELL_URL", "")
OUT_FILE = "muellabfuhr.ics"
CAL_NAME = "Müllabfuhr"
TZ = ZoneInfo("Europe/Berlin")
START_HOUR = 18        # Terminbeginn am Vortag (= Zeitpunkt der Benachrichtigung)
END_HOUR = 6           # Terminende am Abholtag (= frühester Abholzeitpunkt)
ALARM_MINUTES_BEFORE = 0   # 0 = Benachrichtigung genau zum Terminbeginn

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag",
            "Freitag", "Samstag", "Sonntag"]
DTSTAMP = "20260101T000000Z"   # fest, damit sich die Datei nur bei echten Änderungen ändert


def fetch():
    """Lädt die JSON-Daten (3 Versuche). Zum Testen: MUELL_JSON_FILE=datei.json"""
    local = os.environ.get("MUELL_JSON_FILE")
    if local:
        with open(local, encoding="utf-8") as f:
            return json.load(f)
    if not URL:
        raise SystemExit("MUELL_URL fehlt (GitHub-Geheimnis) – Kalender bleibt unverändert.")
    req = urllib.request.Request(URL, headers={
        "User-Agent": "Mozilla/5.0 (Muellkalender)",
        "Accept": "application/json",
    })
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e
            print(f"Versuch {attempt + 1} fehlgeschlagen: {e}", file=sys.stderr)
            _time.sleep(15)
    raise SystemExit(f"Abruf fehlgeschlagen – Kalender bleibt unverändert. ({last})")


def slug(s):
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def esc(s):
    return (s.replace("\\", "\\\\").replace(";", "\\;")
             .replace(",", "\\,").replace("\n", "\\n"))


def utc(dt_local):
    return dt_local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def fold(line):
    """Zeilen nach RFC 5545 auf max. 75 Byte umbrechen (UTF-8-sicher)."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        limit = 75 if not out else 74
        if size + n > limit:
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return "\r\n ".join(out)


def build(data):
    events = {}
    for t in data:
        if not isinstance(t, dict) or not t.get("day") or not t.get("title"):
            continue
        try:
            day = date.fromisoformat(t["day"])
        except ValueError:
            continue
        title = t["title"].strip()
        uid = f"{slug(title)}-{day:%Y%m%d}@muellabfuhr"
        start = datetime.combine(day - timedelta(days=1), time(START_HOUR), TZ)
        end = datetime.combine(day, time(END_HOUR), TZ)
        desc = (f"Abholung am {WEEKDAYS[day.weekday()]}, {day:%d.%m.%Y} "
                f"ab {END_HOUR:02d}:00 Uhr.\nBitte am Vorabend rausstellen.")
        events[uid] = (start, [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{DTSTAMP}",
            f"DTSTART:{utc(start)}",
            f"DTEND:{utc(end)}",
            f"SUMMARY:{esc(title)}",
            f"DESCRIPTION:{esc(desc)}",
            "TRANSP:TRANSPARENT",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{esc(title + ' rausstellen')}",
            f"TRIGGER:-PT{ALARM_MINUTES_BEFORE}M" if ALARM_MINUTES_BEFORE else "TRIGGER:PT0M",
            "END:VALARM",
            "END:VEVENT",
        ])
    return [lines for _, lines in sorted(events.values(), key=lambda e: e[0])]


def main():
    data = fetch()
    if not isinstance(data, list) or not data:
        raise SystemExit("Keine Termine erhalten – Kalender bleibt unverändert.")

    events = build(data)
    today = datetime.now(TZ).date()
    if not any(d for d in data if isinstance(d, dict)
               and d.get("day", "") >= today.isoformat()):
        raise SystemExit("Keine zukünftigen Termine – Kalender bleibt unverändert.")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Muellabfuhr//mymuell ICS//DE",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{CAL_NAME}",
        "X-WR-TIMEZONE:Europe/Berlin",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    for ev in events:
        lines.extend(ev)
    lines.append("END:VCALENDAR")

    content = "\r\n".join(fold(l) for l in lines) + "\r\n"
    with open(OUT_FILE, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    print(f"{len(events)} Termine geschrieben → {OUT_FILE}")


if __name__ == "__main__":
    main()
