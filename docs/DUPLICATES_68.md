# MediaToolkit 68 — completare înainte de implementare

- Foto. Păstrez copiile exacte după SHA-256. Pentru fotografii vizual similare verific separat detaliile pe imagini RGB mai mari decât amprenta de 27×27, inclusiv diferențe locale. Când nu pot confirma, marchez perechea numai pentru revizuire, fără gruparea sau mutarea ei ca duplicat. Verific imagini aproape identice cu modificări locale și copii recomprimate.
- Video. Păstrez criteriile existente pentru gruparea automată. Caut și fragmente comune la un decalaj temporal constant în clipuri de durate diferite, cu mai multe cadre distincte și ordonate. Limitez munca suplimentară la candidați vizuali, fără comparații exhaustive între toate fișierele. Expun indiciile suplimentare doar pentru revizuire manuală. Testez decupaje, durate diferite și cadre statice.
- Siguranță. Nu rulez mutări pe colecțiile personale. Testez cu date sintetice și documentez separat limitele și rezultatele.

## Rezultat implementat

Pentru fotografii cu amprente apropiate, filtrul nou compară RGB la 108 × 108, global și pe zone de 6 × 6 pixeli, după transformarea sugerată. Se acceptă cel mult 6 niveluri de diferență medie globală și 22 în zona cea mai diferită. O modificare locală de 12 × 10 pixeli a trimis perechea sintetică la revizuire, fără mutare. Copia redimensionată și recomprimată a rămas probabilă. Diferențe foarte mici se pot pierde prin redimensionare. Pentru identitate binară folosiți verificarea exactă SHA-256.

Pentru clipuri a căror durată diferă cu peste 0,25 s, verificarea suplimentară caută trei cadre distincte la același decalaj, cu un interval de cel puțin două secunde. Modul Strict indexează suplimentar două cadre pe secundă în primul minut. Pentru potriviri prin eșantioanele anterioare se pot verifica și ferestre în jurul unei ancore ulterioare. Se verifică suplimentar cel mult opt candidați pe clip. Un fragment de 6 secunde început la secunda 16,5 dintr-un clip de 26 de secunde a apărut pentru revizuire, cu fișierele păstrate pe loc. Scenele repetate, secvențele foarte scurte, schimbarea vitezei sau lipsa unei ancore pot da rezultate incerte. Modul Strict consumă mai mult timp de decodare.

Perechile marcate `manual:photo` sau `manual:fragment` sunt excluse de la gruparea automată pe baza acestor indicii. Începeți cu „Raport complet (fără mutare)” și apoi „Verifică perechile din plan”. Previzualizarea ține cont de decalajul estimat. O nouă analiză este necesară pentru colecțiile cu planuri vechi.
