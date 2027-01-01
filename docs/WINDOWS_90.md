# Windows 90 — plan înainte de implementare

Continui optimizarea de dinaintea misiunii de calitate. Din cele 974 de erori ale simulării, 448 sunt refuzuri FFmpeg din cauza ratei excesive de erori la decodare. Evit repetarea inutilă a erorilor deterministe la fiecare scanare, fără a elimina fișierul din evidență și fără a-l trata automat drept corupt.

Memoria erorilor va fi locală, atomică, versionată și legată de identitatea și eșantioane distribuite din sursă, mod/viteză și runtime-ul FFmpeg/FFprobe. Nu memorez blocaje, acces refuzat, disc deconectat, lipsă spațiu, timeout sau instrument lipsă. O modificare a sursei sau a runtime-ului invalidează eroarea. O opțiune explicită permite reîncercarea celor memorate; succesul elimină eroarea veche. Jurnalul afișează mesajul original și faptul că eroarea a fost reutilizată. Scanările obișnuite API păstrează implicit reîncercarea; interfața poate folosi memoria cu opțiune de reîncercare.

Testez invalidarea, excluderea erorilor tranzitorii, scrierea întreruptă, reîncercarea și refacerea locului de lucru după eroare. Nu reduc pragurile vizuale și nu trimit date personale în CI. Măsurătorile pe corpus controlat vor fi prezentate separat de durata reală de 69 de minute a colecției.

Misiunea de calitate continuă separat: rămân de extins indicatorii și calibrarea încrederii, reluarea analizei de reclasificare și unificarea vechiului motor de planuri. Nu aplic reclasificări orientative colecției personale.

Implementat și testat local: 5 teste de memorie/integrare, 2 de interfață/candidați și 7 regresii live au trecut. Invalidarea include extensia și condițiile de decodare, inclusiv bugetul de fire și traseul PyAV. Un test pe două copii locale (discul C, provenite din fișiere cu erori) a durat 0,969 s inițial și 0,047 s la reluare; ambele erori sunt afișate și la reluare, cu mesajele originale. SHA-256 al copiilor a rămas identic, zero mutări. Acesta nu este un benchmark al întregului disc G.

