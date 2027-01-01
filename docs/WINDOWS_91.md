# Windows 91 — Undo pentru reclasificare

Plan înainte de implementare. Reclasificarea folosește două redenumiri pe fișier. Undo generic inversează astăzi o singură redenumire, astfel încât primul clic poate lăsa un exemplar la numele temporar. Adaug o operație Undo pentru întregul plan, legată de jurnalul existent și de un intent persistent.

Înainte de restaurare verific toate fișierele finale cu SHA-256 și refuz conflictele. Restaurarea numelor rulează în ordinea inversă a operațiilor, fără suprascriere; faza scurtă de redenumire se finalizează sigur chiar dacă se cere anularea. Întreruperea procesului se poate relua din intent și jurnal. Verificarea finală păstrează dovada SHA-256. Un singur clic pe Undo global va trata noile reclasificări ca o operație completă. Previzualizarea va avea și un buton dedicat.

Testez swap, Undo complet, anulare înaintea schimbărilor, conflict, întrerupere și reluare. Toate testele sunt pe fișiere de probă; nu reclasific automat colecția personală. Calitatea perceptuală extinsă, calibrarea încrederii, reluarea analizei de reclasificare și unificarea motorului vechi rămân deschise.

Testarea fizică pe G (exFAT) a reprodus schimbarea identificatorului la redenumire: Undo generic refuza a doua etapă, deși conținutul era identic. Restaurarea lotului verifică acum SHA-256 pentru toate exemplarele și reface strict identitățile deja dovedite, fără relaxarea operației generice pe fișiere. Patru scenarii fizice în directoare temporare proprii pe G au trecut: swap/Undo, întrerupere înaintea confirmării în jurnal, anularea aplicării după publicare și reluarea aplicării. Nu au fost folosite sau mutate clipuri personale în aceste probe. Regresiile automate includ și simularea schimbării identificatorilor pentru CI.

