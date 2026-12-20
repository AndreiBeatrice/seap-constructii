# Șantierul public – achiziții publice de construcții din SEAP

Site static, în limba română, despre procedurile de achiziție publică din România pentru:
- **CPV 45**: lucrări de construcții;
- **CPV 71**: servicii de arhitectură, inginerie, proiectare și supraveghere.

Datele sunt **reale**, preluate din SEAP/SICAP. Nu există nicio valoare simulată sau estimată.

> Date orientative, actualizate la data din `data/meta.json`; verificați anunțul original.

## Ce conține

| Perioadă | Sursă | Ce aduce |
|---|---|---|
| 01.01.2024 – 30.09.2026 | rapoartele trimestriale „Achiziții publice” de pe [data.gov.ro](https://data.gov.ro/dataset/achizitii-publice-2026) (Agenția pentru Agenda Digitală a României) | anunțuri de inițiere (proceduri lansate) și contracte (câștigători, valori) |
| 02.11.2026 – 20.12.2026 | export CSV din [e-licitatie.ro](https://e-licitatie.ro/pub/notices/contract-notices/list/0/0) | anunțuri de participare, cu termene |

Setul curent are în jur de 24.700 de proceduri lansate și 42.700 de contracte. Cifrele exacte sunt în `data/meta.json`.

## Structura

| Cale | Rol |
|---|---|
| `index.html`, `despre.html` | paginile site-ului |
| `css/style.css` | stiluri (identitate de șantier, mod întunecat) |
| `js/app.js`, `js/charts.js`, `js/judete.js` | logica, graficele SVG, harta de plăci |
| `data/raw/datagov/manifest.json` | adresa, dimensiunea și SHA-256 ale rapoartelor data.gov.ro folosite (fișierele, de sute de MB, nu sunt în depozit) |
| `data/raw/export/` | exporturi CSV din e-licitatie.ro, neschimbate |
| `data/raw/anaf_judete.json` | CUI autoritate → județul sediului, din registrul public ANAF |
| `data/proceduri.json` | înregistrările, în format compact pe coloane (`campuri`, `dictionare`, `randuri`); fiecare are sursa exactă (fișier, foaie, rând) |
| `data/respinse.json` | înregistrările CPV 45/71 respinse și motivul (în principal contracte republicate în rapoartele trimestriale următoare) |
| `data/meta.json` | surse, filtre, număr de înregistrări, perioadă, lipsuri, verificări |
| `scripts/datagov.py` | descarcă rapoartele data.gov.ro și le citește (`.xls`, `.xlsx`, `.ods`) |
| `scripts/build_data.py` | construiește `data/*.json` din toate sursele |
| `scripts/judete_anaf.py` | completează județul autorităților din ANAF (după CUI) |
| `scripts/collect_seap.py` | colector lent pentru listele publice SEAP (se oprește la orice blocaj) |
| `PROMPT.md` | promptul folosit |

## Cum actualizezi datele

Ai nevoie de Python 3.10+ și de bibliotecile `pandas` și `python-calamine`:
```bash
pip install pandas python-calamine
python scripts/datagov.py        # descarcă rapoartele data.gov.ro (~370 MB) și verifică manifestul
python scripts/build_data.py     # construiește data/*.json
python scripts/judete_anaf.py    # caută în ANAF doar CUI-urile noi, fără județ
python scripts/build_data.py     # a doua rulare folosește județele aduse din ANAF
```
`build_data.py` afișează câte înregistrări a păstrat, câte a respins și de ce. Afișează și verificarea totalurilor: suma pe județe trebuie să fie egală cu totalul general, atât pentru valoarea estimată, cât și pentru valoarea contractelor.

**Când apare un trimestru nou pe data.gov.ro:** adaugă cele două fișiere („Anunțuri de inițiere publicate” și „Contracte”) în lista `FISIERE` din `scripts/datagov.py`, apoi rulează pașii de mai sus.

**Exporturi manuale din e-licitatie.ro:** salvează CSV-ul în `data/raw/export/`, cu un nume care spune perioada. SEAP limitează numărul de înregistrări dintr-un export, așa că exportă pe perioade scurte.

## Cum sunt tratate contractele

- **Un contract** este identificat prin anunțul de atribuire, lot, numărul și data contractului și valoare.
- **Asocierile de firme** apar în raport pe rânduri separate, fiecare cu valoarea totală. Pe site sunt unite într-un singur câștigător („A + B”), iar valoarea este numărată o singură dată.
- **Republicările** (același contract raportat din nou într-un trimestru următor) sunt respinse ca duplicate, cu trimitere la prima apariție.
- **Acordurile-cadru:** valoarea unui acord-cadru este un plafon, nu o cheltuială. Totalurile de contracte și topul câștigătorilor numără doar contractele obișnuite și contractele subsecvente.
- **Data** unui contract pe site este data publicării anunțului de atribuire. Unele contracte semnate înainte de 2024 au fost raportate abia în 2024–2026.

## Vizualizare locală

Site-ul citește JSON prin `fetch`, deci are nevoie de un server web:
```bash
python -m http.server 8000
```
Apoi deschide http://localhost:8000.

## Publicare pe GitHub Pages

Depozitul trebuie să fie public, cu GitHub Pages pornit din ramura `main`, folderul rădăcină (`/`). Setarea se face în *Settings → Pages*.

## Limitări

- **Octombrie 2026 lipsește.** Raportul data.gov.ro pentru T4 2026 nu e încă publicat, iar exportul manual începe la 2 noiembrie 2026. Contractele atribuite după 30.09.2026 nu sunt încă incluse.
- **Județul este al autorității.** Pentru 2024 T1–T3 vine din raportul data.gov.ro. Pentru restul vine din registrul public ANAF, după CUI (sediul social). Locul lucrării poate fi altul: companiile naționale au sediul în București.
- **Titlul contractelor.** Raportul de contracte nu are titlul procedurii. Îl preluăm din anunțul de inițiere când acesta e în perioada colectată (cam jumătate din cazuri). Altfel apare denumirea codului CPV, marcată „titlu indisponibil în sursă”.
- **Starea procedurilor** este cea din momentul în care a fost generat raportul trimestrial. O procedură „în desfășurare” în raportul din 2024 poate fi între timp atribuită.
- **Termene** există doar pentru anunțurile din exportul e-licitatie.ro (din noiembrie 2026).
- **Monede.** Procedurile declarate în altă monedă decât RON (câteva zeci) apar cu valoarea „date indisponibile”. Nu se face conversie.
- **Fără link direct.** Sursele nu conțin identificatorul intern al procedurii. Detaliul arată numărul anunțului, după care îl poți căuta în SEAP.
- **Clasificare proprie.** Subdomeniile (drumuri, clădiri, rețele etc.) sunt o clasificare proprie, după prefixul CPV.
- **Date personale eliminate.** E-mailurile, telefoanele și CNP-urile valide sunt eliminate. Numele câștigătorilor persoane fizice sau PFA sunt înlocuite.
