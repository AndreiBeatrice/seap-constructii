#!/usr/bin/env python3
"""
Colector LENT pentru listele publice SEAP (e-licitatie.ro).

- Citește doar listele publice (aceleași date JSON pe care le încarcă pagina
  publică de căutare); fără cont, fără ocolirea vreunei protecții.
- Pauză lungă între cereri (implicit 15 s + aleator), o singură cerere odată.
- Se OPREȘTE imediat la orice răspuns care nu este JSON valid (pagină
  „Acces restricționat”, CAPTCHA, eroare HTTP, 429 etc.) și salvează progresul.
- Salvează fiecare pagină brută în data/raw/<tip>/<an-luna>_cpv<cod>_p<n>.json
- Ține evidența în data/raw/progress.json, ca să se poată relua.

Utilizare:
  python3 scripts/collect_seap.py --months 2024-01            # test pe o lună
  python3 scripts/collect_seap.py --from 2024-01 --to 2026-12 # colectare completă
Opțiuni: --types cn,ca  --cpv 45000000,71000000  --pause 15  --page-size 50
"""
import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://e-licitatie.ro"
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROGRESS = RAW / "progress.json"
CPV_IDS = RAW / "cpv_ids.json"
TZ = ZoneInfo("Europe/Bucharest")
UA = "Mozilla/5.0 (proiect academic de date deschise; colectare lenta)"

# tip -> (endpoint, pagina publică folosită ca Referer)
TYPES = {
    "cn": ("/api-pub/NoticeCommon/GetCNoticeList/", "/pub/notices/contract-notices/list/0/0"),
    "ca": ("/api-pub/NoticeCommon/GetCANoticeList/", "/pub/notices/contract-award-notices/list/0/0"),
}


class Blocked(Exception):
    """SEAP a răspuns cu ceva ce nu este JSON: ne oprim."""


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def request(method, path, referer, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json, text/plain, */*")
    req.add_header("Referer", BASE + referer)
    if data is not None:
        req.add_header("Content-Type", "application/json;charset=UTF-8")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raise Blocked(f"HTTP {e.code} la {path}")
    except urllib.error.URLError as e:
        raise Blocked(f"Eroare de rețea la {path}: {e.reason}")
    text = raw.decode("utf-8", errors="replace")
    if status != 200 or not text.lstrip().startswith(("{", "[")):
        snippet = " ".join(text[:300].split())
        raise Blocked(f"Răspuns non-JSON (HTTP {status}) la {path}: {snippet}")
    return json.loads(text)


class Pacer:
    def __init__(self, pause):
        self.pause = pause
        self.last = 0.0

    def wait(self):
        delay = self.pause + random.uniform(0, self.pause * 0.5)
        remaining = self.last + delay - time.time()
        if remaining > 0:
            time.sleep(remaining)
        self.last = time.time()


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def month_range(start, end):
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    while (y, m) <= (ey, em):
        yield f"{y:04d}-{m:02d}"
        m += 1
        if m == 13:
            y, m = y + 1, 1


def month_bounds_utc(month):
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=TZ)
    nxt = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ)
    end = nxt - timedelta(seconds=1)
    fmt = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return fmt(start), fmt(end)


def cpv_id(code, pacer):
    ids = load_json(CPV_IDS, {})
    if code in ids:
        return ids[code]
    pacer.wait()
    res = request("GET", f"/api-pub/ComboPub/searchCpvs/?filter={code}&pageSize=5", "/pub")
    match = [i for i in res.get("items", []) if i.get("text", "").startswith(code)]
    if not match:
        raise SystemExit(f"Codul CPV {code} nu a fost găsit în SEAP.")
    ids[code] = match[0]["id"]
    save_json(CPV_IDS, ids)
    return ids[code]


def collect(kind, month, cpv_code, cpv_db_id, page_size, pacer, progress):
    key = f"{kind}|{month}|{cpv_code}"
    state = progress["tasks"].get(key, {"done": False, "next_page": 0, "total": None})
    if state["done"]:
        log(f"{key}: deja terminat, sar peste")
        return
    endpoint, referer = TYPES[kind]
    start, end = month_bounds_utc(month)
    page = state["next_page"]
    while True:
        body = {
            "sysNoticeTypeIds": [], "sortProperties": [], "pageSize": page_size,
            "hasUnansweredQuestions": False, "pageIndex": page,
            "startPublicationDate": start, "endPublicationDate": end,
            "cPVId": cpv_db_id,
        }
        pacer.wait()
        res = request("POST", endpoint, referer, body)
        out = RAW / kind / f"{month}_cpv{cpv_code}_p{page:03d}.json"
        save_json(out, {
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": BASE + endpoint, "request": body, "response": res,
        })
        total = res.get("total", 0)
        n = len(res.get("items", []))
        log(f"{key}: pagina {page} -> {n} înregistrări (total raportat {total})")
        page += 1
        state.update(next_page=page, total=total)
        progress["tasks"][key] = state
        save_json(PROGRESS, progress)
        if n == 0 or page * page_size >= total:
            break
    state["done"] = True
    progress["tasks"][key] = state
    save_json(PROGRESS, progress)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", help="listă de luni AAAA-LL separate prin virgulă")
    ap.add_argument("--from", dest="frm")
    ap.add_argument("--to")
    ap.add_argument("--types", default="cn,ca")
    ap.add_argument("--cpv", default="45000000,71000000")
    ap.add_argument("--pause", type=float, default=15.0)
    ap.add_argument("--page-size", type=int, default=50)
    a = ap.parse_args()

    months = a.months.split(",") if a.months else list(month_range(a.frm, a.to))
    progress = load_json(PROGRESS, {"tasks": {}})
    pacer = Pacer(a.pause)
    try:
        cpvs = {c: cpv_id(c, pacer) for c in a.cpv.split(",")}
        for month in months:
            for kind in a.types.split(","):
                for code, db_id in cpvs.items():
                    collect(kind, month, code, db_id, a.page_size, pacer, progress)
    except Blocked as e:
        progress["stopped"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reason": str(e)}
        save_json(PROGRESS, progress)
        log(f"OPRIT: {e}")
        log("Progresul a fost salvat. Nu reîncerca automat; anunță utilizatorul.")
        sys.exit(2)
    progress.pop("stopped", None)
    save_json(PROGRESS, progress)
    log("Gata.")


if __name__ == "__main__":
    main()
