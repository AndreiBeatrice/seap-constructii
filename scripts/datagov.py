#!/usr/bin/env python3
"""
Sursa principală 2024–2026: seturile de date deschise „Achiziții publice <an>” de pe data.gov.ro
(publicate de Agenția pentru Agenda Digitală a României, exporturi trimestriale din SEAP).

Folosim două rapoarte pe trimestru:
  - „Anunțuri de inițiere publicate”  -> anunțuri de participare (proceduri)
  - „Contracte”                        -> anunțuri de atribuire (câștigători, valori de contract)

Rulare:
  python scripts/datagov.py            descarcă fișierele lipsă în data/raw/datagov/ și scrie manifest.json
Fișierele originale (sute de MB) NU sunt urcate în depozit (.gitignore); manifest.json păstrează
adresa, dimensiunea și amprenta SHA-256 a fiecăruia, ca oricine să le poată descărca și verifica.

build_data.py importă acest modul și citește fișierele cu `randuri(...)`.
"""
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "raw" / "datagov"
MANIFEST = DIR / "manifest.json"

B24 = "https://data.gov.ro/dataset/ed84773a-06c6-4016-ad59-8f1d06b8ec1d/resource"
B25 = "https://data.gov.ro/dataset/e0cf7ffc-1fa0-4ffb-a82f-c83981d81f21/resource"
B26 = "https://data.gov.ro/dataset/e8d22de4-f8ce-4b42-8561-98d2481ddef9/resource"
SETURI = {
    "2024": "https://data.gov.ro/dataset/achizitii-publice-2024",
    "2025": "https://data.gov.ro/dataset/achizitii-publice-2025",
    "2026": "https://data.gov.ro/dataset/achizitii-publice-2026",
}

# (fișier local, url) – cea mai recentă versiune publicată pentru fiecare trimestru
FISIERE = [
    ("initiere_2024T1.xls", f"{B24}/dd78e931-b65c-4215-8b38-db0e052e79fc/download/datagov-raport-anunturi-de-initiere-publicate-t-i-2024.xls"),
    ("initiere_2024T2.xls", f"{B24}/34251237-79c6-4af0-bfdf-a8bf30eae62a/download/datagov-raport-anunturi-de-initiere-publicate-t-ii-2024.xls"),
    ("initiere_2024T3.xls", f"{B24}/98b99e9d-b73f-4701-9ed9-1c541ff6d856/download/datagov-raport-anunturi-de-initiere-publicate-tiii.xls"),
    ("initiere_2024T4.xlsx", f"{B24}/9c3607d4-eb68-47a7-a386-85659d13d3cc/download/datagov-raport-anunturi-de-initiere-publicate-t-iv_2024.xlsx"),
    ("initiere_2025T1.xlsx", f"{B25}/6bcc924b-fdb7-482c-91dc-d57751c58b5c/download/datagov_raport_anunturi-de-initiere-publicate_t1_2025.xlsx"),
    ("initiere_2025T2.xlsx", f"{B25}/49940d22-9a5a-41ff-92a6-da7d3ef45800/download/anunturi-de-initiere-publicate-t2-2025.xlsx"),
    ("initiere_2025T3.xlsx", f"{B25}/64e18773-e97c-4478-9b3d-3654d58b020f/download/datagov-anunturi-de-initiere-publicate-tiii-2025.xlsx"),
    ("initiere_2025T4.xlsx", f"{B25}/92e3dcec-41ff-4771-895b-6ec880a5ad6a/download/anunuri-de-iniiere-publicate-t_iv_2025.xlsx"),
    ("initiere_2026T1.xlsx", f"{B26}/5720192a-dc9a-428f-9ac6-bd055a06da95/download/raport-anunturi-de-initiere-publicate-ti-2026.xlsx"),
    ("initiere_2026T2.ods", f"{B26}/80a3d434-29c7-42eb-8d25-eb1457175101/download/datagov-raport-anunturi-de-intiere-publicate_tii.ods"),
    ("initiere_2026T3.xlsx", f"{B26}/bfdbebd2-f563-4fe7-aa2e-d98c48025a62/download/raport-anunturi-de-intiere-publicate-tiii.xlsx"),
    ("contracte_2024T1.xls", f"{B24}/24acca3c-2993-41a3-966b-ebb574df48c4/download/datagov-raport-contracte-publicate-t-i-2024.xls"),
    ("contracte_2024T2.xls", f"{B24}/c5f1fefc-7940-47ff-ac08-8783ea6484cf/download/datagov-raport-contracte-publicate-t-ii-2024.xls"),
    ("contracte_2024T3.xls", f"{B24}/9844ef50-42f2-4e53-affb-402dad0044a0/download/datagov-raport-contracte-tiii.xls"),
    ("contracte_2024T4.xlsx", f"{B24}/429bccb5-055c-42d0-891d-922dc5197ca7/download/datagov-raport-contracte-t-iv_2024.xlsx"),
    ("contracte_2025T1.xlsx", f"{B25}/7344eeaf-c478-4f87-9669-c1bac3e521a8/download/datagov_raport_contracte_t1_2025.xlsx"),
    ("contracte_2025T2.xlsx", f"{B25}/91947695-b315-4d72-b292-84bd57a9c72b/download/contracte-t2-2025.xlsx"),
    ("contracte_2025T3.xlsx", f"{B25}/e2ef5a81-59ec-4789-9baa-fd175b217893/download/datagov-contracte-tiii-2025.xlsx"),
    ("contracte_2025T4.xlsx", f"{B25}/a1936e88-7fc5-4ffc-af65-6f946e98a005/download/contracte-t_iv_2025.xlsx"),
    ("contracte_2026T1.xlsx", f"{B26}/f78b2b07-8f7c-4367-9a96-cd7318572f20/download/raport-contracte-ti-2026.xlsx"),
    ("contracte_2026T2.ods", f"{B26}/2c9237d1-b9c0-4fc3-ad8a-959a7973cc2c/download/datagov-raport-contracte_tii.ods"),
    ("contracte_2026T3.xlsx", f"{B26}/a71cec4f-eb69-4e25-9a96-8a85be7d0564/download/raport-contracte-tiii.xlsx"),
]


def norm(h):
    s = unicodedata.normalize("NFD", str(h or "")).lower()
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


# câmp -> predicat pe antetul normalizat (prima coloană care se potrivește câștigă)
REGULI = {
    "autoritate": lambda h: h == "autoritate contractanta",
    "cui": lambda h: h in ("cui", "cui autoritate contractanta"),
    "tip_autoritate": lambda h: h == "tip autoritate",
    "judet": lambda h: h == "judet",
    "localitate": lambda h: h == "localitate",
    "nr_initiere": lambda h: h == "numar anunt initiere",
    "data_publicare": lambda h: h == "data publicare",
    "tip_anunt": lambda h: h == "tip anunt",
    "tip_procedura": lambda h: h == "tip procedura",
    "stare": lambda h: h == "stare procedura",
    "tip_contract": lambda h: h == "tip contract",
    "denumire": lambda h: h == "denumire procedura",
    "cpv": lambda h: h == "cod cpv",
    "denumire_cpv": lambda h: h == "denumire cpv",
    "nr_lot": lambda h: h == "numar lot",
    "valoare_estimata": lambda h: h.startswith("valoare estimata procedura"),
    "nr_atribuire": lambda h: h == "numar anunt atribuire",
    "data_contract": lambda h: h == "data contract",
    "nr_contract": lambda h: h == "numar contract",
    "acord_cadru": lambda h: h.startswith("incheia"),
    "valoare_contract": lambda h: h.startswith("valoare contract"),
    "ofertant": lambda h: h.startswith("ofertant"),
    "cui_ofertant": lambda h: h.startswith("cui ofertant"),
    "tara_ofertant": lambda h: h == "tara",
}


def harta(antet):
    n = [norm(h) for h in antet]
    m = {}
    for camp, p in REGULI.items():
        for j, h in enumerate(n):
            if p(h):
                m[camp] = j
                break
    # moneda: coloana „Moneda*” imediat după valoarea estimată a procedurii
    if "valoare_estimata" in m and m["valoare_estimata"] + 1 < len(n) and n[m["valoare_estimata"] + 1].startswith("moneda"):
        m["moneda"] = m["valoare_estimata"] + 1
    # data anunțului de atribuire: a doua coloană „Data publicare”, după „Numar anunt atribuire”
    if "nr_atribuire" in m:
        for j in range(m["nr_atribuire"] + 1, len(n)):
            if n[j] in ("data publicare", "data publicare1"):
                m["data_atribuire"] = j
                break
    return m


def _gol(v):
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip())


def randuri(nume):
    """Generează (foaie, rândul din foaie numerotat ca în Excel, dict câmp -> valoare brută).
    Antetul este rândul care începe cu „Autoritate contractanta”; foile fără antet îl reiau pe cel anterior.
    Foile „Legenda” sunt ignorate."""
    import pandas as pd
    foi = pd.read_excel(DIR / nume, sheet_name=None, header=None, engine="calamine", dtype=object)
    m = None
    for foaie, df in foi.items():
        if norm(foaie).startswith("legenda"):
            continue
        for i, rand in enumerate(df.itertuples(index=False, name=None), start=1):
            if rand and norm(rand[0]) == "autoritate contractanta":
                m = harta(rand)
                continue
            if m is None or all(_gol(v) for v in rand):
                continue
            yield foaie, i, {c: (None if _gol(rand[j]) else rand[j]) for c, j in m.items() if j < len(rand)}


# ---------- conversii ----------
def text(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = " ".join(str(v).split())
    return s or None


def cod(v):
    """CUI / număr: 4230487.0 -> "4230487"; „RO 123” -> "123"."""
    s = text(v)
    if not s:
        return None
    d = re.sub(r"^(RO|R)\s*", "", s, flags=re.I)
    return d if d.isdigit() else s


def suma(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"\s", "", str(v))
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d+", s):
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def zi(v):
    """datetime / „02.01.2024 21:00” / „2024-01-02” -> "2024-01-02" """
    if v is None:
        return None
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    return m.group(0) if m else None


def cpv8(v):
    s = text(v) or ""
    m = re.match(r"(\d{8})", s)
    return m.group(1) if m else None


# ---------- descărcare ----------
def sha256(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def descarca():
    DIR.mkdir(parents=True, exist_ok=True)
    man = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    for nume, url in FISIERE:
        p = DIR / nume
        if not p.exists():
            print(f"descarc {nume} ...", flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "seap-constructii (proiect de curs)"})
            with urllib.request.urlopen(req, timeout=900) as r, p.open("wb") as f:
                while b := r.read(1 << 20):
                    f.write(b)
            time.sleep(2)
        info = man.get(nume, {})
        if info.get("bytes") != p.stat().st_size or "sha256" not in info:
            info = {"url": url, "set_de_date": SETURI[nume.split("_")[1][:4]], "bytes": p.stat().st_size,
                    "sha256": sha256(p), "descarcat": info.get("descarcat") or datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        man[nume] = info
        print(f"ok {nume} {info['bytes']:>11,} B sha256={info['sha256'][:12]}…")
    MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def lipsa():
    return [n for n, _ in FISIERE if not (DIR / n).exists()]


if __name__ == "__main__":
    descarca()
    sys.exit(0)
