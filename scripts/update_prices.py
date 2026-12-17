#!/usr/bin/env python3
"""Actualizează monitor.json cu prețurile din Monitorul Prețurilor.

Pentru fiecare produs (11 = benzină standard, 21 = motorină standard, 31 = GPL)
se ia PRIMUL rezultat din lista returnată (ordonată după distanță).
Dacă oricare dintre cele trei cereri eșuează sau returnează date invalide,
scriptul iese cu eroare și monitor.json NU este modificat.
"""
import json
import ssl
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = ("https://monitorulpreturilor.info/pmonsvc/Gas/GetGasItemsByUat"
        "?UatId=179132&CSVGasCatalogProductIds={pid}&OrderBy=dist")
PRODUCTS = {"benzina": 11, "motorina": 21, "gpl": 31}
# Interval de siguranță (lei/litru) ca să nu publicăm o valoare aberantă.
SANE = {"benzina": (3, 20), "motorina": (3, 20), "gpl": (1, 12)}
OUT = "monitor.json"


def local(tag):
    return tag.rsplit("}", 1)[-1]


def child(el, name):
    for c in el:
        if local(c.tag) == name:
            return c
    return None


def text(el, *path):
    for name in path:
        el = child(el, name) if el is not None else None
    return (el.text or "").strip() if el is not None and el.text else ""


def fetch(pid, tries=3):
    """Cerere HTTPS. Serverul monitorulpreturilor.info nu trimite certificatul
    intermediar, deci verificarea standard eșuează cu CERTIFICATE_VERIFY_FAILED.
    Încercăm mai întâi cu verificare completă; doar dacă eșuează din cauza
    certificatului, repetăm fără verificare (datele sunt publice și sunt
    validate ulterior de intervalul SANE)."""
    url = BASE.format(pid=pid)
    headers = {"User-Agent": "Mozilla/5.0 (preturi-combustibili bot)"}
    unverified = ssl.create_default_context()
    unverified.check_hostname = False
    unverified.verify_mode = ssl.CERT_NONE
    ctx = None  # None = verificare completă
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=45, context=ctx) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            if ctx is None and "CERTIFICATE_VERIFY_FAILED" in str(e):
                print("AVERTISMENT: certificat incomplet, repet fără verificare TLS", file=sys.stderr)
                ctx = unverified
                continue
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"cerere eșuată pentru ProductId={pid}: {last}")


def first_item(xml_bytes, key):
    root = ET.fromstring(xml_bytes)
    for p in root.iter():
        if local(p.tag) == "GasProduct":
            price = text(p, "Price")
            network = text(p, "Network", "Name")
            name = text(p, "Name")
            value = float(price)
            lo, hi = SANE[key]
            if not lo <= value <= hi:
                raise ValueError(f"{key}: preț în afara intervalului: {value}")
            return f"{value:.2f}", f"{network} - {name}"
    raise ValueError(f"{key}: lista de rezultate este goală")


def main():
    result = {}
    for key, pid in PRODUCTS.items():
        price, source = first_item(fetch(pid), key)
        result[key] = (price, source)
        print(f"{key}: {price} ({source})")

    today = datetime.now(ZoneInfo("Europe/Bucharest"))
    data = [{
        "date": f"{today.day}/{today.month}/{today.year}",
        "pret_benzina": result["benzina"][0],
        "sursa_benzina": result["benzina"][1],
        "pret_motorina": result["motorina"][0],
        "sursa_motorina": result["motorina"][1],
        "pret_gpl": result["gpl"][0],
        "sursa_gpl": result["gpl"][1],
    }]
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"{OUT} actualizat")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"EROARE: {e}", file=sys.stderr)
        sys.exit(1)
