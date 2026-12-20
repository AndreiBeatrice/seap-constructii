#!/usr/bin/env python3
"""
Completează județul autorităților contractante după CUI, din serviciul public ANAF
(https://webservicesp.anaf.ro/api/PlatitorTvaRest/v9/tva).

- Citește CUI-urile autorităților din data/proceduri.json (rulați întâi build_data.py).
- Interoghează ANAF în loturi de cel mult 100 de CUI-uri, cu pauză între cereri.
- Păstrează DOAR: CUI, denumirea din ANAF și județul sediului social
  (fără adrese, telefoane etc.).
- Rezultatul: data/raw/anaf_judete.json (cache; CUI-urile deja căutate nu se mai cer).
După rulare, rulați din nou build_data.py, care folosește cache-ul.
"""
import json
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "raw" / "anaf_judete.json"
URL = "https://webservicesp.anaf.ro/api/PlatitorTvaRest/v9/tva"
PAUZA = 3.0


def judet_din(found):
    sed = found.get("adresa_sediu_social") or {}
    j = (sed.get("sdenumire_Judet") or "").strip()
    if not j:  # rezervă: „JUD. OLT, ...” sau „MUNICIPIUL BUCUREŞTI, ...” din adresa generală
        adr = (found.get("date_generale") or {}).get("adresa") or ""
        if adr.upper().startswith("JUD."):
            j = adr[4:].split(",")[0].strip()
        elif adr.upper().startswith("MUNICIPIUL BUCURE"):
            j = "MUNICIPIUL BUCUREȘTI"
    return j or None


def main():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_data import citeste_compact
    recs = citeste_compact()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    # doar autoritățile fără județ (cele din rapoartele 2024 T1–T3 îl au deja în sursă)
    cuis = sorted({r["cui_autoritate"] for r in recs
                   if r.get("cui_autoritate") and not r.get("judet") and str(r["cui_autoritate"]).isdigit()} - set(cache))
    print(f"CUI-uri de căutat: {len(cuis)} (în cache: {len(cache)})")
    azi = date.today().isoformat()
    for i in range(0, len(cuis), 100):
        lot = cuis[i:i + 100]
        body = json.dumps([{"cui": int(c), "data": azi} for c in lot]).encode()
        req = urllib.request.Request(URL, data=body, method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read().decode("utf-8"))
        for f in res.get("found", []):
            g = f.get("date_generale") or {}
            cache[str(g.get("cui"))] = {"denumire_anaf": g.get("denumire"), "judet": judet_din(f), "verificat": azi}
        for c in res.get("notFound", []):
            cache[str(c)] = {"denumire_anaf": None, "judet": None, "verificat": azi, "nota": "negăsit în ANAF"}
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"lot {i // 100 + 1}: {len(lot)} CUI -> găsite {len(res.get('found', []))}, negăsite {len(res.get('notFound', []))}")
        time.sleep(PAUZA)
    fara = [c for c, v in cache.items() if not v.get("judet")]
    print(f"Total în cache: {len(cache)}; fără județ: {len(fara)} {fara[:10]}")


if __name__ == "__main__":
    main()
