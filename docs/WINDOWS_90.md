# Windows 90 — plan înainte de implementare

Continui optimizarea de dinaintea misiunii de calitate. Din cele 974 de erori ale simulării, 448 sunt refuzuri FFmpeg din cauza ratei excesive de erori la decodare. Evit repetarea inutilă a erorilor deterministe la fiecare scanare, fără a elimina fișierul din evidență și fără a-l trata automat drept corupt.

Memoria erorilor va fi locală, atomică, versionată și legată de identitatea și eșantioane distribuite din sursă, mod/viteză și runtime-ul FFmpeg/FFprobe. Nu memorez blocaje, acces refuzat, disc deconectat, lipsă spațiu, timeout sau instrument lipsă. O modificare a sursei sau a runtime-ului invalidează eroarea. O opțiune explicită permite reîncercarea celor memorate; succesul elimină eroarea veche. Jurnalul afișează mesajul original și faptul că eroarea a fost reutilizată. Scanările obișnuite API păstrează implicit reîncercarea; interfața poate folosi memoria cu opțiune de reîncercare.

Testez invalidarea, excluderea erorilor tranzitorii, scrierea întreruptă, reîncercarea și refacerea locului de lucru după eroare. Nu reduc pragurile vizuale și nu trimit date personale în CI. Măsurătorile pe corpus controlat vor fi prezentate separat de durata reală de 69 de minute a colecției.

Misiunea de calitate continuă separat: rămân de extins indicatorii și calibrarea încrederii, reluarea analizei de reclasificare și unificarea vechiului motor de planuri. Nu aplic reclasificări orientative colecției personale.

