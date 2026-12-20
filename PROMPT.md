# Promptul folosit

Textul de mai jos este promptul inițial folosit pentru acest proiect (cursul „Utilizarea inteligenței artificiale”).

---

CONTEXT
Construiesc, pentru examenul la cursul „Utilizarea inteligenței artificiale”, un site public și interactiv despre achizițiile publice din domeniul CONSTRUCȚIILOR din România, pe baza datelor REALE din SEAP/SICAP (e-licitatie.ro). Site-ul va fi într-un depozit GitHub public, cu GitHub Pages, și îl voi partaja altor persoane.

SCOP ȘI ARIE
- Toată țara, procedurile publicate de la 01.01.2024 până la data colectării.
- Coduri CPV: diviziunea 45 (lucrări de construcții) și diviziunea 71 (servicii de arhitectură, inginerie, proiectare, supraveghere).

COLECTAREA DATELOR (reale, fără simulări)
1. Folosește browserul meu (Claude în Chrome) ca să intri pe e-licitatie.ro și să colectezi datele din secțiunea publică de căutare a procedurilor și a contractelor. Nu inventa nicio procedură, valoare, autoritate sau câștigător.
2. Mai întâi verifică dacă SEAP oferă export al rezultatelor căutării (CSV sau Excel). Dacă da, folosește-l, în loturi lunare, pe fiecare cod CPV. Dacă nu, citește lista de rezultate pagină cu pagină și deschide pagina unei proceduri doar când detaliul e necesar (proceduri deschise sau valori mari).
3. Începe cu un TEST pe o singură lună. Raportează-mi câte înregistrări ai obținut, ce câmpuri sunt disponibile și cât ar dura colectarea completă. Continuă doar după confirmarea mea.
4. Salvează progresul în data/raw/progress.json (lunile și CPV-urile terminate), ca să putem relua fără să pierdem munca. Salvează fiecare lot în data/raw/.
5. Respectă site-ul: ritm rezonabil, pauze între cereri, fără paralelizare agresivă. Dacă apare un CAPTCHA, o limitare sau un blocaj, oprește-te și spune-mi. Nu ocoli nicio protecție.
6. Păstrează doar date publice despre proceduri. Elimină orice date personale (persoane fizice, e-mailuri, telefoane).
7. Scrie scripts/build_data.py, care citește data/raw/, filtrează CPV 45* și 71*, deduplică, normalizează câmpurile (id procedură, autoritate, județ, obiect, CPV, valoare estimată, procedură, dată publicare, termen, stare, câștigător, valoare contract, link către anunțul original) și generează data/*.json. Scriptul trebuie să raporteze înregistrările respinse și motivul.
8. Scrie în data/meta.json data colectării, sursa, filtrele folosite, numărul de înregistrări și perioada acoperită.

SITE
Site static (HTML, CSS, JavaScript, fără server, fără cont), în limba română, care citește data/*.json prin fetch relativ. Funcții:
- Pagină de start cu cifre mari animate (proceduri, valoare totală, perioadă, data colectării).
- Hartă interactivă a județelor (hartă de plăci sau SVG simplificat încorporat), colorată după valoare sau număr; la click se filtrează tot site-ul pe județ.
- Filtre: perioadă, județ, CPV (45 și 71, cu subdomenii: drumuri, clădiri, rețele, instalații, reabilitări, proiectare, supraveghere), tip de procedură, interval de valoare, stare, text liber.
- Grafice: valoare pe județ, top autorități contractante, top câștigători, evoluție lunară 2024–2026, distribuția pe tipuri de procedură.
- Carduri cu proceduri, cu detaliu (câmpuri complete, explicația codului CPV, link către anunțul original).
- Bară de termene pentru procedurile deschise.
- Pagină „Despre proiect”, pentru examen: procesul optimizat, promptul folosit, cum a fost colectat datele, limitări, concluzii.
- Secțiune „Metodologie și surse”.

DESIGN
Identitate de șantier: galben-semnalizare și gri-antracit, benzi de avertizare ca accent, fundal discret de planșă tehnică, tipografie clară și contrastată, iconițe de macara, cască și drum. Atractiv, dar sobru. Mobile-first, mod întunecat, animații discrete, fără dependențe externe nesigure.

REGULI
- Fiecare cifră de pe site trebuie să poată fi urmărită până la o înregistrare sursă.
- Afișează vizibil: „Date orientative, colectate din SEAP la [data]; verificați anunțul original.”
- Dacă lipsesc date, afișează „date indisponibile”; nu estima.
- Verifică totalurile prin cod (suma pe județe = totalul general) și raportează diferențele.
- Cod simplu, necomprimat, ușor de modificat.

LIVRABIL
1. Mai întâi, spune-mi planul în 5 rânduri (ce poți colecta, câmpurile, durata estimată) și așteaptă confirmarea mea.
2. Apoi testul pe o lună, apoi colectarea completă, apoi site-ul.
3. Fișiere: index.html, css/, js/, data/, scripts/, README.md (în română, cu limitări) și PROMPT.md cu acest prompt.
4. La final, raportează în 5 rânduri: câte înregistrări reale s-au încărcat, perioada, ce nu a mers.
5. Pregătește publicarea: depozit public, GitHub Pages din ramura main, rădăcină.
