# Windows 71

## Validare locală

Cod b969c8a. În suita de 81 de teste, 80 au trecut direct. Am corectat simularea butonului Start pentru parametrul style și am repetat testul cu succes în setul de 20 de verificări, inclusiv trei cazuri noi. Testul interfeței reale cu date temporare a înregistrat 6 analizate, 5 copii suplimentare, 6 mutate și zero erori. Testele au inclus 1 → 4 → 1 analize simultane, extrase de la secundele 98 și 99 din 150, promovarea variantei lungi, JPEG local cu sursa identică și apelul de extragere forțată Shell. Nu s-au rulat mutări pe colecția personală. Validarea inventarului și citirea duratelor pentru QT, M1V și 3GPP nu demonstrează decodarea completă a colecției.

## Utilizare

În Duplicate Video alegeți Parțială, Totală sau Exacte. În Duplicate Photo alegeți Exacte sau Probabile. Start autorizează mutarea tuturor exemplarelor asociate, inclusiv _a. Testați inițial pe un folder mic. La anulare mutările confirmate rămân pe disc. Undo inversează câte o operație inclusiv redenumirile. Nu se șterg originale.

Doar selectorul de paralelism se aplică live dintre cele trei selectoare de analiză. La reducerea limitei se termină citirile deja pornite. Valoarea inițială este 2. Pe un HDD, 4 citiri concurente pot fi mai lente. Contorul Duplicate numără exemplarele suplimentare, Mutate include și primul exemplar. Analizate include și intrările încheiate cu eroare. Progresul individual pe etape este estimativ. Pentru operațiile fără total măsurabil se afișează activitatea.

Exacte verifică SHA-256 numai la dimensiuni repetate. Viteza nu schimbă acest criteriu. În analiza foto de asemănare, Rapid, Mediu și Lent folosesc până la 160, 300 sau 600 de puncte ORB. Chipurile pot indica fotografii diferite cu aceeași persoană. În modul video parțial se folosesc ferestrele versiunii 70. În modul total se decodifică intervale consecutive de 60 s până la durata declarată. Se compară 1, 2 sau 4 cadre pe secundă. Se cer minimum patru cadre distincte la decalaj constant pe cel puțin trei secunde. Scenele comune precum genericele pot grupa clipuri diferite. Un eșantion are maximum 128 de rezultate preliminare. Decupajele, modificarea vitezei, secvențele scurte și cadrele statice pot scăpa. Indexul temporar folosește spațiu pe discul de sistem.

Prima potrivire stabilește grupul și folderul. Copiile binare intră în Duplicate exacte, asemănările foto în Duplicate probabile și fragmentele video în Duplicate posibile. Un fișier ulterior asociat unui membru intră în grupul existent. Prioritatea video este durata, apoi numărul de pixeli, frecvența cadrelor și rata de biți estimată. Aceste criterii nu garantează calitatea vizuală. La foto au prioritate rezoluția și dimensiunea. Un conflict sau o anulare poate lăsa un grup parțial mutat.

Thumbnail Fixer încearcă extragerea forțată prin IThumbnailCache, apoi verifică miniatura Shell. Dacă nu o obține, încearcă un cadru la 1, 0 și 5 secunde. Un JPEG local separat nu schimbă pictograma Explorer. Miniaturile locale persistă în folderul Miniaturi din datele aplicației. Raportul CSV mapează numele JPEG la original.

Adăugare înainte de implementare. Selector live 1, 2 sau 4 analize simultane cu publicarea rezultatelor pe rând. Afișez separat analizate, rămase, duplicate, mutate și erori.

Plan înainte de implementare. Livrez local QT, 3GPP și M1V. Simplific ecranele de duplicate la mod, viteză și Start. În modul total parcurg întreaga durată la densitate configurabilă, cu index temporal local și confirmare pe cadre distincte. Separ copiile identice, asemănările și fragmentele. Mut imediat rezultatele în foldere separate cu jurnal Undo, protecție la conflicte și promovarea unei variante mai lungi, apoi de calitate superioară la egalitate, la sufixul _a. Păstrez fișierele unice. Afișez contoare live și progres pentru fișier și lot. Încerc extragerea forțată prin cache-ul Explorer pentru miniaturile lipsă, fără rescrierea originalelor. Testez pe date temporare și verific pachetul înainte de promovare.
