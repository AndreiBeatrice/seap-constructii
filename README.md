# Șantierul public – achiziții publice de construcții din SEAP

Site static, în limba română, despre procedurile de achiziție publică din România pentru:
- **CPV 45**: lucrări de construcții;
- **CPV 71**: servicii de arhitectură, inginerie, proiectare și supraveghere.

Datele sunt **reale**, preluate din SEAP/SICAP (e-licitatie.ro). Nu există nicio valoare simulată sau estimată.

> Date orientative, colectate din SEAP la data din `data/meta.json`; verificați anunțul original.

## Structura

| Cale | Rol |
|---|---|
| `index.html`, `despre.html` | paginile site-ului |
| `css/style.css` | stiluri (identitate de șantier, mod întunecat) |
| `js/app.js`, `js/charts.js`, `js/judete.js` | logica, graficele SVG, harta de plăci |
| `data/raw/` | date brute: exporturi CSV din SEAP (`export/`), pagini JSON (`cn/`, `ca/`), `progress.json` |
| `data/proceduri.json` | înregistrările normalizate, fiecare cu câmpul `sursa` (fișier + rând) |
| `data/respinse.json` | înregistrările respinse și motivul |
| `data/meta.json` | data colectării, sursa, filtrele, numărul de înregistrări, perioada, verificările |
| `scripts/collect_seap.py` | colector lent pentru listele publice SEAP (se oprește la orice blocaj) |
| `scripts/judete_anaf.py` | completează județul autorităților din registrul public ANAF (după CUI) |
| `scripts/build_data.py` | construiește `data/*.json` din `data/raw/` |
| `PROMPT.md` | promptul folosit |

## Cum actualizezi datele

1. **Exportul din SEAP (metoda recomandată).**
   - Pe [e-licitatie.ro](https://e-licitatie.ro/pub/notices/contract-notices/list/0/0), în lista de anunțuri, filtrează după perioadă și CPV și apasă exportul CSV.
   - Salvează fișierul în `data/raw/export/`, cu un nume care spune perioada.
   - SEAP limitează numărul de înregistrări dintr-un export, așa că exportă pe perioade scurte.
2. Rulează scripturile:
   ```bash
   python3 scripts/build_data.py
   python3 scripts/judete_anaf.py
   python3 scripts/build_data.py
   ```
   A doua rulare a lui `build_data.py` folosește județele aduse din ANAF.
   Scriptul afișează câte înregistrări a păstrat, câte a respins și de ce, plus verificarea totalurilor (suma pe județe = totalul general).
3. Opțional, colectorul automat lent:
   ```bash
   python3 scripts/collect_seap.py --months 2024-01 --pause 15
   ```
   Colectorul se oprește la primul răspuns care nu e JSON (de exemplu „Acces restricționat”) și salvează progresul. Nu reîncerca imediat.

## Vizualizare locală

Site-ul citește JSON prin `fetch`, deci are nevoie de un server web:
```bash
python3 -m http.server 8000
```
Apoi deschide http://localhost:8000.

## Publicare pe GitHub Pages

Depozitul trebuie să fie public, cu GitHub Pages pornit din ramura `main`, folderul rădăcină (`/`). Setarea se face în *Settings → Pages*.

## Limitări

- **Acoperire parțială.** Perioada cerută era 01.01.2024 – data colectării. Setul actual acoperă doar perioada din `data/meta.json`. La colectarea automată, SEAP a răspuns cu „Acces restricționat”, iar colectarea a fost oprită fără ocolirea protecției.
- **Județul este al sediului autorității.** SEAP nu include județul în export. `scripts/judete_anaf.py` îl preia din registrul public ANAF, după CUI-ul autorității. Locul lucrării poate fi altul: companiile naționale au sediul în București.
- **Fără câștigători.** Câștigătorii și valorile contractelor se găsesc în anunțurile de atribuire, care nu sunt încă colectate.
- **Fără link direct.** Exportul CSV nu conține identificatorul intern al procedurii. Detaliul arată numărul anunțului, după care îl poți căuta în SEAP.
- **Acorduri-cadru.** Valorile estimate ale acordurilor-cadru sunt valori maxime și pot domina totalurile.
- **Clasificare proprie.** Subdomeniile (drumuri, clădiri, rețele etc.) sunt o clasificare proprie, după prefixul CPV.
- **Date personale eliminate.** E-mailurile, telefoanele și CNP-urile valide sunt eliminate. Numele câștigătorilor persoane fizice sau PFA sunt înlocuite.
