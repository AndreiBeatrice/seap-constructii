#!/usr/bin/env python3
"""
Construiește data/*.json pentru site din sursele brute din data/raw/.

Surse (în ordinea priorității; la duplicat se păstrează prima):
  1. data/raw/datagov/*   rapoartele trimestriale „Achiziții publice” de pe data.gov.ro
                          (anunțuri de inițiere + contracte), 2024 T1 – 2026 T3; vezi scripts/datagov.py
  2. data/raw/{cn,ca}/*.json  pagini din listele publice SEAP (colectare lentă, scripts/collect_seap.py)
  3. data/raw/export/*.csv    exporturi CSV făcute manual din e-licitatie.ro

Pași: citește -> păstrează doar CPV 45* și 71* -> normalizează câmpurile -> elimină datele personale
-> deduplică -> completează județul (ANAF, după CUI) -> verifică totalurile -> scrie:
   data/proceduri.json   înregistrările, în format compact (vezi scrie_compact); fiecare are sursa exactă
   data/respinse.json    înregistrările CPV 45/71 respinse și motivul
                         (rândurile cu alt CPV din rapoartele data.gov.ro sunt doar numărate în meta.json)
   data/meta.json        data colectării, surse, filtre, număr, perioadă, verificări
Nu estimează nimic: un câmp absent rămâne null („date indisponibile” pe site).
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datagov  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
SEAP = "https://e-licitatie.ro"

# Subdomenii după prefixul CPV (primul prefix care se potrivește câștigă).
SUBDOMENII = [
    ("supraveghere", ("71520", "71521", "71247", "71540", "71541", "71248", "71631")),
    ("proiectare", ("71220", "71221", "71222", "71223", "7124", "71320", "71321", "71322", "71323", "71326", "71327", "71328", "71240", "71242", "71245", "71246")),
    ("drumuri", ("45233", "45221", "45222", "45234", "45235", "45236", "45230", "45231000")),
    ("rețele", ("45231", "45232", "45240", "45246", "45247", "45248", "45252", "45253", "45259")),
    ("instalații", ("4531", "4532", "4533", "4534", "4535", "45259")),
    ("reabilitări", ("45453", "45454", "45262690", "45212350", "45443")),
    ("clădiri", ("4521",)),
]

CNP = re.compile(r"\b[1-8]\d{12}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?:\+?40|0)\s?[237]\d{2}[\s.-]?\d{3}[\s.-]?\d{3}")
PERS_FIZ = re.compile(r"\b(PFA|P\.F\.A\.|I\.?I\.?|I\.?F\.?|persoan[aă] fizic[aă]|[iî]ntreprindere individual[aă]|[iî]ntreprindere familial[aă])\b", re.I)


JUDETE = ["Alba", "Arad", "Argeș", "Bacău", "Bihor", "Bistrița-Năsăud", "Botoșani", "Brașov", "Brăila",
          "București", "Buzău", "Caraș-Severin", "Călărași", "Cluj", "Constanța", "Covasna", "Dâmbovița",
          "Dolj", "Galați", "Giurgiu", "Gorj", "Harghita", "Hunedoara", "Ialomița", "Iași", "Ilfov",
          "Maramureș", "Mehedinți", "Mureș", "Neamț", "Olt", "Prahova", "Satu Mare", "Sălaj", "Sibiu",
          "Suceava", "Teleorman", "Timiș", "Tulcea", "Vaslui", "Vâlcea", "Vrancea"]


def _cheie(s):
    import unicodedata
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).upper().replace("MUNICIPIUL ", "").replace("JUDETUL ", "").strip()


_JUD = {_cheie(j): j for j in JUDETE}


def nume_judet(s):
    """„IAŞI” / „MUNICIPIUL BUCUREŞTI” -> „Iași” / „București”; necunoscut -> textul original."""
    return _JUD.get(_cheie(s), s)


def subdomeniu(cpv):
    if not cpv:
        return None
    for nume, prefixe in SUBDOMENII:
        if cpv.startswith(prefixe):
            return nume
    return "alte lucrări (45)" if cpv.startswith("45") else "alte servicii (71)"


def este_cnp(c):
    """CNP valid (cu cifra de control). Codurile de proiect/ATR din titluri nu trec."""
    c = str(c)
    if not re.fullmatch(r"[1-8]\d{12}", c):
        return False
    luna, zi = int(c[3:5]), int(c[5:7])
    if not (1 <= luna <= 12 and 1 <= zi <= 31):
        return False
    s = sum(int(a) * int(b) for a, b in zip(c[:12], "279146358279")) % 11
    return int(c[12]) == (1 if s == 10 else s)


def curata_text(s):
    if s is None:
        return None
    s = EMAIL.sub("[e-mail eliminat]", str(s))
    s = PHONE.sub("[telefon eliminat]", s)
    s = CNP.sub(lambda m: "[cod personal eliminat]" if este_cnp(m.group()) else m.group(), s)
    return " ".join(s.split())


def txt(obj):
    """Câmpurile SEAP de tip {id, text} -> text."""
    if isinstance(obj, dict):
        return obj.get("text")
    return obj


def get(item, *keys):
    for k in keys:
        v = item.get(k)
        if v not in (None, "", []):
            return v
    return None


def split_cpv(s):
    # "45000000-7 - Lucrari de constructii (Rev.2)"
    if not s:
        return None, None
    m = re.match(r"\s*(\d{8})(?:-\d)?\s*-?\s*(.*)", s)
    if not m:
        return None, s
    return m.group(1), re.sub(r"\s*\(Rev\.2\)\s*$", "", m.group(2)).strip() or None


def split_autoritate(s):
    # "3519607 - Comuna Vinga"
    if not s:
        return None, None
    m = re.match(r"\s*(?:RO|R)?\s*(\d+)\s*-\s*(.*)", s, re.I)
    return (m.group(1), m.group(2).strip()) if m else (None, s.strip())


def castigator_public(nume, cui):
    """Întoarce (nume, cui) fără date personale."""
    if not nume:
        return None, None
    if PERS_FIZ.search(nume) or (cui and este_cnp(cui)):
        return "persoană fizică / PFA (nume eliminat)", None
    return curata_text(nume), cui


def data_iso(s):
    return s[:10] if isinstance(s, str) and len(s) >= 10 else None


def normalizeaza(kind, it, sursa, luna):
    cpv, cpv_den = split_cpv(get(it, "cpvCodeAndName"))
    cui, aut = split_autoritate(get(it, "contractingAuthorityNameAndFN", "contractingAuthorityName"))
    proc_id = get(it, "procedureId")
    rec = {
        "id": f"{kind}-{get(it, 'noticeNo') or get(it, 'cNoticeId', 'caNoticeId', 'noticeId')}",
        "tip_anunt": "participare" if kind == "cn" else "atribuire",
        "nr_anunt": get(it, "noticeNo"),
        "id_procedura": proc_id,
        "autoritate": curata_text(aut),
        "cui_autoritate": cui,
        "judet": get(it, "county", "countyName"),  # lista publică nu îl conține de obicei
        "obiect": curata_text(get(it, "contractTitle", "contractName")),
        "cpv": cpv,
        "cpv_denumire": cpv_den,
        "subdomeniu": subdomeniu(cpv),
        "tip_contract": txt(get(it, "sysAcquisitionContractType")),
        "procedura": txt(get(it, "sysProcedureType")),
        "valoare_estimata": get(it, "estimatedValueRon"),
        # Filtrul SEAP e pe data publicării; lista nu dă data exactă, ci data
        # ultimei schimbări de stare a anunțului. Păstrăm luna cerută (sigură).
        "luna_publicare": luna,
        "data_publicare": data_iso(get(it, "publicationDate", "noticePublicationDate")),
        "data_stare_anunt": data_iso(get(it, "noticeStateDate")),
        "termen": get(it, "maxTenderReceiptDeadline", "minTenderReceiptDeadline"),
        "stare": txt(get(it, "sysProcedureState")) or txt(get(it, "sysNoticeState")),
        "castigator": None,
        "cui_castigator": None,
        "valoare_contract": get(it, "ronContractValue", "contractValueRon", "contractValue"),
        "link": f"{SEAP}/pub/procedure/view/{proc_id}" if proc_id else None,
        "sursa": sursa,
    }
    w = get(it, "winner", "winnerTitle", "winners")
    if isinstance(w, list):
        w = "; ".join(str(txt(x) or x) for x in w)
    nume, wcui = castigator_public(txt(w) if w else None, get(it, "winnerFiscalNumber"))
    rec["castigator"], rec["cui_castigator"] = nume, wcui
    return rec


def valoare_ro(s):
    """ "856710,43 RON" -> (856710.43, "RON") """
    if not s or not s.strip():
        return None, None
    parti = s.strip().split()
    try:
        return float(parti[0].replace(".", "").replace(",", ".")), (parti[1] if len(parti) > 1 else None)
    except ValueError:
        return None, None


def data_ro(s):
    """ "20.12.2026 15:09:52" -> ("2026-12-20", "15:09:52") """
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}:\d{2}(?::\d{2})?))?", s or "")
    return (f"{m.group(3)}-{m.group(2)}-{m.group(1)}", m.group(4)) if m else (None, None)


def din_csv(rand, sursa):
    """Rând din exportul CSV „Anunțuri de inițiere” (participare) din SEAP."""
    cpv, cpv_den = split_cpv(rand.get("Cod CPV"))
    cui, aut = split_autoritate(rand.get("Autoritate contractanta"))
    data_pub, _ = data_ro(rand.get("Data publicare"))
    termen_zi, termen_ora = data_ro(rand.get("Data limita depunere"))
    val, moneda = valoare_ro(rand.get("Valoare estimata"))
    nr = (rand.get("Numar anunt(Sau numar publicare JOUE)") or "").strip()
    return {
        "id": f"cn-{nr}",
        "tip_anunt": "participare",
        "nr_anunt": nr or None,
        "id_procedura": None,
        "autoritate": curata_text(aut),
        "cui_autoritate": cui,
        "judet": None,
        "obiect": curata_text(rand.get("Denumire contract")),
        "cpv": cpv,
        "cpv_denumire": cpv_den,
        "subdomeniu": subdomeniu(cpv),
        "tip_contract": rand.get("Tipul contractului") or None,
        "procedura": rand.get("Tip procedura") or None,
        "valoare_estimata": val if moneda in (None, "RON") else None,
        "luna_publicare": data_pub[:7] if data_pub else None,
        "data_publicare": data_pub,
        "data_stare_anunt": None,
        "termen": f"{termen_zi}T{termen_ora}" if termen_zi and termen_ora else termen_zi,
        "stare": rand.get("Stare procedura") or None,
        "castigator": None,
        "cui_castigator": None,
        "valoare_contract": None,
        "link": None,
        "sursa": sursa,
    }


def curata_cpv_den(v):
    s = datagov.text(v)
    return re.sub(r"\s*\(Rev\.2\)\s*$", "", s).strip() or None if s else None


def gol_rec(**kv):
    """Înregistrare cu toate câmpurile, null implicit."""
    rec = dict.fromkeys(CAMPURI)
    rec.update(kv)
    return rec


def colecteaza_datagov(procesate, respinse, alt_cpv, randuri_citite):
    """Rapoartele data.gov.ro: întâi anunțurile de inițiere, apoi contractele (anunțuri de atribuire)."""
    T, Z, C, S = datagov.text, datagov.zi, datagov.cod, datagov.suma
    titluri = {}
    for fis, _ in datagov.FISIERE:
        if not fis.startswith("initiere_"):
            continue
        for foaie, nr, d in datagov.randuri(fis):
            randuri_citite[fis] += 1
            sursa = f"data/raw/datagov/{fis}#{foaie}!rândul {nr}"
            cpv = datagov.cpv8(d.get("cpv"))
            if not cpv:
                respinse.append({"sursa": sursa, "motiv": "cod CPV lipsă"}); continue
            if not cpv.startswith(("45", "71")):
                alt_cpv[fis] += 1; continue
            nr_anunt = T(d.get("nr_initiere"))
            if not nr_anunt:
                respinse.append({"sursa": sursa, "motiv": "număr anunț lipsă"}); continue
            rid = f"cn-{nr_anunt}"
            if rid in procesate:
                # rapoartele din 2026 T3 au câte un rând pe lot: păstrăm procedura o singură dată
                if procesate[rid]["sursa"].split("#")[0] != sursa.split("#")[0]:
                    respinse.append({"sursa": sursa, "motiv": f"duplicat al {procesate[rid]['sursa']}"})
                continue
            data_pub = Z(d.get("data_publicare"))
            moneda = (T(d.get("moneda")) or "RON").upper()
            jud = T(d.get("judet"))
            rec = gol_rec(
                tip_anunt="participare", nr_anunt=nr_anunt,
                autoritate=curata_text(T(d.get("autoritate"))), cui_autoritate=C(d.get("cui")),
                judet=nume_judet(jud) if jud else None,
                judet_sursa="data.gov.ro – județul autorității, din raportul SEAP" if jud else None,
                obiect=curata_text(T(d.get("denumire"))), cpv=cpv, cpv_denumire=curata_cpv_den(d.get("denumire_cpv")),
                subdomeniu=subdomeniu(cpv), tip_contract=T(d.get("tip_contract")), procedura=T(d.get("tip_procedura")),
                # valoarea se păstrează doar când moneda declarată este RON (altfel: „date indisponibile”)
                valoare_estimata=S(d.get("valoare_estimata")) if moneda == "RON" else None,
                luna_publicare=data_pub[:7] if data_pub else None, data_publicare=data_pub,
                stare={"Suspended": "Suspendata"}.get(T(d.get("stare")), T(d.get("stare"))), sursa=sursa)
            if not rec["luna_publicare"]:
                respinse.append({"sursa": sursa, "motiv": "dată publicare lipsă"}); continue
            procesate[rid] = rec
            titluri[nr_anunt] = rec["obiect"]

    pe_cheie, pe_lot = {}, Counter()
    for fis, _ in datagov.FISIERE:
        if not fis.startswith("contracte_"):
            continue
        for foaie, nr, d in datagov.randuri(fis):
            randuri_citite[fis] += 1
            sursa = f"data/raw/datagov/{fis}#{foaie}!rândul {nr}"
            cpv = datagov.cpv8(d.get("cpv"))
            if not cpv:
                respinse.append({"sursa": sursa, "motiv": "cod CPV lipsă"}); continue
            if not cpv.startswith(("45", "71")):
                alt_cpv[fis] += 1; continue
            nr_atr = T(d.get("nr_atribuire"))
            data_atr = Z(d.get("data_atribuire"))
            if not nr_atr or not data_atr:
                respinse.append({"sursa": sursa, "motiv": "număr sau dată a anunțului de atribuire lipsă"}); continue
            lot = T(d.get("nr_lot")) or "1"
            val = S(d.get("valoare_contract"))
            nr_ctr, data_ctr = T(d.get("nr_contract")), Z(d.get("data_contract"))
            # un contract = (anunț de atribuire, lot, număr contract, data contractului, valoare);
            # rândurile cu aceeași cheie sunt membrii asocierii câștigătoare (fiecare cu valoarea totală)
            cheie = (nr_atr, lot, nr_ctr, data_ctr, val)
            nume, wcui = castigator_public(T(d.get("ofertant")), C(d.get("cui_ofertant")))
            rec = pe_cheie.get(cheie)
            if rec is not None:
                if nume and (nume, wcui) not in rec["_c"]:
                    rec["_c"].append((nume, wcui))
                if rec["sursa"].split("#")[0] != sursa.split("#")[0]:
                    # același contract, raportat din nou într-un raport din alt trimestru
                    respinse.append({"sursa": sursa, "motiv": f"duplicat al {rec['sursa']} (republicare în alt raport trimestrial)"})
                continue
            nr_ini = T(d.get("nr_initiere"))
            rec = gol_rec(
                tip_anunt="atribuire", nr_anunt=nr_atr, nr_initiere=nr_ini,
                autoritate=curata_text(T(d.get("autoritate"))), cui_autoritate=C(d.get("cui")),
                obiect=titluri.get(nr_ini), cpv=cpv, cpv_denumire=curata_cpv_den(d.get("denumire_cpv")),
                subdomeniu=subdomeniu(cpv), tip_contract=T(d.get("tip_contract")), procedura=T(d.get("tip_procedura")),
                luna_publicare=data_atr[:7], data_publicare=data_atr, data_contract=data_ctr, nr_contract=nr_ctr,
                stare="Atribuita", valoare_contract=val, acord_cadru=T(d.get("acord_cadru")), nr_lot=lot,
                sursa=sursa)
            rec["_c"] = [(nume, wcui)] if nume else []
            pe_cheie[cheie] = rec
            pe_lot[(nr_atr, lot)] += 1
    vazut = Counter()
    for (nr_atr, lot, *_), rec in pe_cheie.items():
        vazut[(nr_atr, lot)] += 1
        k = vazut[(nr_atr, lot)]
        rid = f"ca-{nr_atr}-L{lot}" + (f"-{k}" if pe_lot[(nr_atr, lot)] > 1 else "")
        c = rec.pop("_c")
        rec["castigator"] = " + ".join(n for n, _ in c) or None
        rec["cui_castigator"] = ", ".join(x for _, x in c if x) or None
        procesate[rid] = rec


# Format compact pentru data/proceduri.json (≈ 70.000 de înregistrări):
#   {"format": "coloane-v1", "campuri": [...], "dictionare": {camp: [valori]}, "randuri": [[...], ...]}
# Câmpurile din DICTIONAR sunt scrise ca index în lista lor; rândurile își pierd valorile null de la coadă.
# js/app.js reface obiectele obișnuite (vezi expand() în load()).
CAMPURI = ["tip_anunt", "nr_anunt", "nr_initiere", "autoritate", "cui_autoritate", "judet", "judet_sursa", "obiect",
           "cpv", "cpv_denumire", "subdomeniu", "tip_contract", "procedura", "valoare_estimata", "luna_publicare",
           "data_publicare", "data_stare_anunt", "termen", "stare", "castigator", "cui_castigator", "valoare_contract",
           "acord_cadru", "data_contract", "nr_contract", "nr_lot", "id_procedura", "link", "sursa"]
DICTIONAR = {"tip_anunt", "autoritate", "cui_autoritate", "judet", "judet_sursa", "cpv", "cpv_denumire", "subdomeniu",
             "tip_contract", "procedura", "stare", "castigator", "acord_cadru", "sursa_fisier"}


def scrie_compact(recs, path):
    campuri = [c for c in CAMPURI if c != "sursa"] + ["sursa_fisier", "sursa_loc"]
    dict_idx = {c: {} for c in DICTIONAR}
    randuri = []
    for r in recs:
        r = dict(r)
        r["sursa_fisier"], _, r["sursa_loc"] = (r.get("sursa") or "").partition("#")
        rand = []
        for c in campuri:
            v = r.get(c)
            if isinstance(v, float):
                v = int(v) if v.is_integer() else round(v, 2)
            if c in DICTIONAR and v is not None:
                v = dict_idx[c].setdefault(v, len(dict_idx[c]))
            rand.append(v)
        while rand and rand[-1] is None:
            rand.pop()
        randuri.append(rand)
    out = {"format": "coloane-v1", "campuri": campuri,
           "dictionare": {c: list(m) for c, m in dict_idx.items()}, "randuri": randuri}
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def colecteaza():
    """Citește toate sursele; întoarce (procesate, respinse, collected, alt_cpv, randuri_citite)."""
    procesate, respinse = {}, []
    collected = []
    filtre = []
    alt_cpv, randuri_citite = Counter(), Counter()

    if datagov.lipsa():
        print(f"Lipsesc fișierele data.gov.ro: {', '.join(datagov.lipsa())}. Rulați întâi: python scripts/datagov.py",
              file=sys.stderr)
        sys.exit(1)
    colecteaza_datagov(procesate, respinse, alt_cpv, randuri_citite)
    man = json.loads(datagov.MANIFEST.read_text(encoding="utf-8")) if datagov.MANIFEST.exists() else {}
    collected += [v.get("descarcat") for v in man.values()]

    for kind in ("cn", "ca"):
        for f in sorted((RAW / kind).glob("*.json")):
            page = json.loads(f.read_text(encoding="utf-8"))
            collected.append(page.get("collected_at"))
            filtre.append(page.get("request"))
            sursa = str(f.relative_to(ROOT))
            for idx, it in enumerate(page.get("response", {}).get("items", [])):
                rec = normalizeaza(kind, it, f"{sursa}#{idx}", f.name[:7])
                if not rec["cpv"]:
                    respinse.append({"sursa": rec["sursa"], "motiv": "cod CPV lipsă"}); continue
                if not rec["cpv"].startswith(("45", "71")):
                    respinse.append({"sursa": rec["sursa"], "motiv": f"CPV în afara 45/71 ({rec['cpv']})"}); continue
                if not re.fullmatch(r"\d{4}-\d{2}", rec["luna_publicare"] or ""):
                    respinse.append({"sursa": rec["sursa"], "motiv": "lună de publicare necunoscută"}); continue
                if rec["id"] in procesate:
                    respinse.append({"sursa": rec["sursa"], "motiv": f"duplicat al {procesate[rec['id']]['sursa']}"}); continue
                procesate[rec["id"]] = rec

    for f in sorted((RAW / "export").glob("*.csv")):
        collected.append(datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat())
        sursa_f = str(f.relative_to(ROOT))
        with f.open(encoding="utf-8-sig", newline="") as fh:
            for idx, rand in enumerate(csv.DictReader(fh), start=1):
                rec = din_csv(rand, f"{sursa_f}#înregistrarea {idx}")
                if not rec["cpv"]:
                    respinse.append({"sursa": rec["sursa"], "motiv": "cod CPV lipsă"}); continue
                if not rec["cpv"].startswith(("45", "71")):
                    respinse.append({"sursa": rec["sursa"], "motiv": f"CPV în afara 45/71 ({rec['cpv']})"}); continue
                if not rec["luna_publicare"]:
                    respinse.append({"sursa": rec["sursa"], "motiv": "dată publicare lipsă"}); continue
                if rec["id"] in procesate:
                    respinse.append({"sursa": rec["sursa"], "motiv": f"duplicat al {procesate[rec['id']]['sursa']}"}); continue
                procesate[rec["id"]] = rec

    return procesate, respinse, collected, alt_cpv, randuri_citite


def verifica(recs, camp):
    """Suma pe județe (inclusiv „necunoscut”) trebuie să fie egală cu totalul general."""
    total = sum(r.get(camp) or 0 for r in recs)
    pe_judet = defaultdict(float)
    for r in recs:
        pe_judet[r.get("judet") or "necunoscut"] += r.get(camp) or 0
    dif = round(total - sum(pe_judet.values()), 2) + 0.0
    return round(total, 2), round(sum(pe_judet.values()), 2), (0.0 if abs(dif) < 0.01 else dif)


def citeste_compact(path=OUT / "proceduri.json"):
    """data/proceduri.json (format coloane-v1) -> listă de dicționare obișnuite."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    C, D = d["campuri"], d["dictionare"]
    recs = []
    for r in d["randuri"]:
        o = {c: (r[i] if i < len(r) else None) for i, c in enumerate(C)}
        for c, vals in D.items():
            if o.get(c) is not None:
                o[c] = vals[o[c]]
        recs.append(o)
    return recs


def main():
    procesate, respinse, collected, alt_cpv, randuri_citite = colecteaza()

    # Județul: din raportul data.gov.ro când există (2024 T1–T3), altfel din cache-ul ANAF
    # (sediul social al autorității, după CUI) – vezi scripts/judete_anaf.py
    anaf_f = RAW / "anaf_judete.json"
    anaf = json.loads(anaf_f.read_text(encoding="utf-8")) if anaf_f.exists() else {}
    for r in procesate.values():
        if not r.get("judet") and r.get("cui_autoritate") and (anaf.get(r["cui_autoritate"]) or {}).get("judet"):
            r["judet"] = nume_judet(anaf[r["cui_autoritate"]]["judet"])
            r["judet_sursa"] = "ANAF – județul sediului autorității (după CUI)"
        elif r.get("judet"):
            r["judet_sursa"] = r.get("judet_sursa") or "SEAP"
        else:
            r["judet_sursa"] = None

    recs = sorted(procesate.values(), key=lambda r: (r.get("data_publicare") or r["luna_publicare"] or ""), reverse=True)

    total, suma_j, dif = verifica(recs, "valoare_estimata")
    total_c, suma_jc, dif_c = verifica(recs, "valoare_contract")
    atrib = [r for r in recs if r["tip_anunt"] == "atribuire"]
    pe_acord = defaultdict(float)
    for r in atrib:
        pe_acord[r.get("acord_cadru") or "necunoscut"] += r.get("valoare_contract") or 0

    date = [r["luna_publicare"] for r in recs]
    man = json.loads(datagov.MANIFEST.read_text(encoding="utf-8")) if datagov.MANIFEST.exists() else {}
    meta = {
        "data_colectarii": max(c for c in collected if c)[:10] if collected else None,
        "sursa": "SEAP/SICAP, prin rapoartele trimestriale „Achiziții publice” de pe data.gov.ro "
                 "(2024 T1 – 2026 T3) și exporturi din e-licitatie.ro (din 2 noiembrie 2026)",
        "surse": [
            {"nume": "data.gov.ro – Achiziții publice 2024, 2025, 2026 (Agenția pentru Agenda Digitală a României)",
             "acopera": "anunțuri de inițiere și contracte, 01.01.2024 – 30.09.2026",
             "fisiere": {k: {"url": v["url"], "sha256": v["sha256"], "set_de_date": v["set_de_date"]} for k, v in sorted(man.items())}},
            {"nume": "e-licitatie.ro – export CSV „Anunțuri de participare”",
             "acopera": "anunțuri de participare, 02.11.2026 – 20.12.2026",
             "fisiere": sorted(str(f.relative_to(ROOT)) for f in (RAW / "export").glob("*.csv"))},
        ],
        "lipsuri": [
            "Octombrie 2026 (01.10 – 01.11.2026): raportul pe T4 2026 nu este încă publicat pe data.gov.ro.",
            "Anunțurile de atribuire după 30.09.2026 nu sunt încă incluse.",
        ],
        "filtre": {"cpv": ["45* (lucrări de construcții)", "71* (arhitectură, inginerie, proiectare, supraveghere)"],
                   "perioada_ceruta": "de la 2024-01-01 până la data colectării"},
        "inregistrari": len(recs),
        "pe_tip_anunt": dict(Counter(r["tip_anunt"] for r in recs)),
        "perioada_acoperita": {"de_la": min(date) if date else None, "pana_la": max(date) if date else None},
        "respinse": len(respinse),
        "motive_respingere": dict(Counter(r["motiv"].split(" (")[0].split(" al ")[0] for r in respinse)),
        "datagov_randuri_citite": dict(sorted(randuri_citite.items())),
        "datagov_cpv_in_afara_45_71": dict(sorted(alt_cpv.items())),
        "verificari": {
            "valoare_estimata_totala": total,
            "suma_pe_judete": suma_j,
            "diferenta": dif,
            "valoare_contracte_totala": total_c,
            "valoare_contracte_suma_pe_judete": suma_jc,
            "valoare_contracte_diferenta": dif_c,
            "valoare_contracte_pe_tip_acord": {k: round(v, 2) for k, v in sorted(pe_acord.items())},
            "fara_judet": sum(1 for r in recs if not r.get("judet")),
            "judet_din_anaf": sum(1 for r in recs if (r.get("judet_sursa") or "").startswith("ANAF")),
            "judet_din_datagov": sum(1 for r in recs if (r.get("judet_sursa") or "").startswith("data.gov.ro")),
            "participare_fara_valoare_estimata": sum(1 for r in recs if r["tip_anunt"] == "participare" and r.get("valoare_estimata") is None),
            "atribuire_fara_valoare_contract": sum(1 for r in atrib if r.get("valoare_contract") is None),
        },
        "nota": "Date orientative; verificați anunțul original în SEAP.",
    }

    OUT.mkdir(exist_ok=True)
    scrie_compact(recs, OUT / "proceduri.json")
    (OUT / "respinse.json").write_text(json.dumps(respinse, ensure_ascii=False, indent=0), encoding="utf-8")
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Înregistrări păstrate: {len(recs)} {meta['pe_tip_anunt']}")
    print(f"Respinse: {len(respinse)}")
    for motiv, n in meta["motive_respingere"].items():
        print(f"  - {motiv}: {n}")
    print(f"Rânduri data.gov.ro cu CPV în afara 45/71 (doar numărate): {sum(alt_cpv.values())}")
    print(f"Verificare valoare estimată: {total:,.2f} RON vs. suma pe județe {suma_j:,.2f} RON -> diferență {dif}")
    print(f"Verificare valoare contracte: {total_c:,.2f} RON vs. suma pe județe {suma_jc:,.2f} RON -> diferență {dif_c}")
    print(f"Fără județ: {meta['verificari']['fara_judet']}")
    if dif != 0 or dif_c != 0:
        print("ATENȚIE: totalurile nu se potrivesc!", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
