# Changelog

## 0.1.0.dev92 — în validare

- Totală pregătește distinct toate vitezele din aceeași decodare; Parțială extrage datele compatibile din memorie.
- Chei de memorie stabile la redenumire, păstrând verificările de mărime, modificare și conținut.
- Memorie persistentă pentru verificarea perechilor și măsurătorile de calitate; migrare compatibilă a măsurătorilor vechi.
- Estimare provizorie înainte de 100 de fișiere și timpi măsurați în jurnal.
- Carantină cu diagnostic distinct pentru media neprocesabilă, protejând erorile tranzitorii și fișierele schimbate între timp.

## 0.1.0.dev91 — în validare

- Undo global și buton dedicat pentru restaurarea întregii reclasificări.
- Intent persistent pentru reluarea restaurării și verificării după întrerupere.
- Compatibilitate exFAT: identitățile schimbate prin redenumire sunt reconciliate numai după dovada SHA-256 a conținutului.
- Aceeași restaurare verificată este folosită la anularea aplicării și la recuperarea unei aplicări întrerupte.

## 0.1.0.dev90 — Windows privat validat

- Memorie atomică pentru erori deterministe de decodare, legată de sursă, mod, viteză, extensie, profil și runtime.
- Opțiune de reîncercare a erorilor memorate; accesul refuzat, timeout-urile și problemele de disc se reîncearcă.
- Mesajul original și data diagnosticului sunt păstrate în jurnal; contor separat pentru erori memorate.
- O analiză reușită elimină eroarea memorată. Fișierele corecte continuă să refolosească semnăturile existente.

## 0.1.0.dev89 — Windows privat

- Verificare strictă a valorilor din cache-ul de măsurători vizuale; JSON invalid, NaN și versiuni vechi determină recalcularea.
- Corectarea testelor de integrare pentru căi Windows scurte/lungi, modele opționale de chipuri și noua verificare a fluxurilor decodate. Testele de respingere a fluxurilor modificate rămân active.

## 0.1.0.dev88 — Windows privat

- Grupurile video mari rezervă sufixele a, b și ab fără coliziuni.
- Previzualizare extinsă a reclasificării: dimensiune, proveniența bitrate-ului, claritate, zgomot, blocuri și filtre.
- Memorie locală versionată pentru măsurătorile cadrelor; scorurile vechi nu sunt reutilizate.
- Cadrele aproape negre sau fără detalii nu decid clasamentul.
- Bitrate video estimat din pachete când fluxul nu declară bitrate, cu proveniență explicită și fără a-l trata drept măsurătoare certă.
- Aplicarea estimărilor vizuale din reclasificare cere verificare manuală explicită.
- Recuperare și Undo pentru redenumiri în două faze; verificare SHA-256 înainte și după.
- Diagnostic distinct pentru rata excesivă de erori FFmpeg la decodare.
- Verificare decodată suplimentară la remux când amprentele pachetelor diferă.
- CI cu dependențe media explicite și FFmpeg Full 9.0.2, conform runtime-ului privat validat.

Misiunea completă de evaluare perceptuală rămâne în dezvoltare. Scorurile fără original de referință sunt estimări.

