#!/usr/bin/env python3
"""
Construiește data/*.json pentru site din paginile brute din data/raw/.

Pași: citește data/raw/{cn,ca}/*.json -> păstrează doar CPV 45* și 71*
-> normalizează câmpurile -> elimină datele personale -> deduplică
-> verifică totalurile -> scrie:
   data/proceduri.json   înregistrările normalizate (fiecare cu fișierul sursă)
   data/respinse.json    înregistrările respinse și motivul
   data/meta.json        data colectării, sursa, filtre, număr, perioadă, verificări
Nu estimează nimic: un câmp absent rămâne null („date indisponibile” pe site).
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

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


def main():
    procesate, respinse = {}, []
    collected = []
    filtre = []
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

    # Județul: din cache-ul ANAF (sediul social al autorității, după CUI) – vezi scripts/judete_anaf.py
    anaf_f = RAW / "anaf_judete.json"
    anaf = json.loads(anaf_f.read_text(encoding="utf-8")) if anaf_f.exists() else {}
    for r in procesate.values():
        if not r["judet"] and r["cui_autoritate"] and (anaf.get(r["cui_autoritate"]) or {}).get("judet"):
            r["judet"] = nume_judet(anaf[r["cui_autoritate"]]["judet"])
            r["judet_sursa"] = "ANAF – județul sediului autorității (după CUI)"
        elif r["judet"]:
            r["judet_sursa"] = "SEAP"
        else:
            r["judet_sursa"] = None

    recs = sorted(procesate.values(), key=lambda r: (r["luna_publicare"], r["data_stare_anunt"] or ""), reverse=True)

    # Verificarea totalurilor: suma pe județe (inclusiv „necunoscut”) = totalul general.
    total = sum(r["valoare_estimata"] or 0 for r in recs)
    pe_judet = defaultdict(float)
    for r in recs:
        pe_judet[r["judet"] or "necunoscut"] += r["valoare_estimata"] or 0
    dif = round(total - sum(pe_judet.values()), 2) + 0.0
    dif = 0.0 if abs(dif) < 0.01 else dif

    date = [r["luna_publicare"] for r in recs]
    meta = {
        "data_colectarii": max(c for c in collected if c)[:10] if collected else None,
        "sursa": "SEAP/SICAP – e-licitatie.ro, liste publice de anunțuri (participare și atribuire)",
        "filtre": {"cpv": ["45* (lucrări de construcții)", "71* (arhitectură, inginerie, proiectare, supraveghere)"],
                   "perioada_ceruta": "de la 2024-01-01 până la data colectării"},
        "inregistrari": len(recs),
        "pe_tip_anunt": dict(Counter(r["tip_anunt"] for r in recs)),
        "perioada_acoperita": {"de_la": min(date) if date else None, "pana_la": max(date) if date else None},
        "respinse": len(respinse),
        "motive_respingere": dict(Counter(r["motiv"].split(" (")[0].split(" al ")[0] for r in respinse)),
        "verificari": {
            "valoare_estimata_totala": round(total, 2),
            "suma_pe_judete": round(sum(pe_judet.values()), 2),
            "diferenta": dif,
            "fara_judet": sum(1 for r in recs if not r["judet"]),
            "judet_din_anaf": sum(1 for r in recs if (r.get("judet_sursa") or "").startswith("ANAF")),
            "fara_valoare_estimata": sum(1 for r in recs if r["valoare_estimata"] is None),
        },
        "nota": "Date orientative; verificați anunțul original în SEAP.",
    }

    OUT.mkdir(exist_ok=True)
    (OUT / "proceduri.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "respinse.json").write_text(json.dumps(respinse, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Înregistrări păstrate: {len(recs)}")
    print(f"Respinse: {len(respinse)}")
    for motiv, n in meta["motive_respingere"].items():
        print(f"  - {motiv}: {n}")
    print(f"Verificare total: {total:,.2f} RON vs. suma pe județe {sum(pe_judet.values()):,.2f} RON -> diferență {dif}")
    if dif != 0:
        print("ATENȚIE: totalurile nu se potrivesc!", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
