# Windows 82

## Utilizare

În Duplicate Video alege Fișiere simultan → Auto. Începe cu două analize, verifică debitul după cel puțin 12 secunde și o finalizare, apoi crește în trepte de două. Economic permite 2, Echilibrat 4 și Maxim 8. Păstrează un nivel superior când depășește cu 5% debitul cel mai bun. Reevaluează după trei minute. Unitatea folosită este durata clipului limitată la 60 s per fișier pregătit din sursă. Durate foarte diferite și viteza discului pot influența selecția. Valorile manuale rămân disponibile.

Pentru Parțială Rapid la MP4, MOV sau M4V H.264 compatibile de cel mult 76.800 pixeli și mai multe ferestre se încearcă o sesiune PyAV. Pentru Mediu și Lent opțiunea de pregătire simultană generează separat eșantioanele la frecvențele inferioare în aceeași trecere. Aceasta poate prelungi prima analiză. Un flux incompatibil sau o fereastră incompletă revine la FFmpeg. Pentru rularea din surse se folosește PyAV 14.2.0. Pachetul privat include biblioteca și licența ei.

Memoria de ferestre este locală. Se verifică identitatea sursei și suma SHA-256 a fiecărei ferestre. Se pot refolosi segmente complete și subintervalele compatibile pe aceeași grilă de timp. Vitezele diferite necesită cadre eșantionate la frecvența cerută. Semnăturile complete vechi rămân utilizabile pentru profilul inițial. Ferestrele noi sunt limitate la prima oră, circa 2 GiB în total și o rezervă de 2 GiB liberi. Contorul Din memorie indică fișiere reutilizate integral. Progresul individual semnalează separat ferestrele reutilizate.

## Măsurători Windows

Date sintetice pe PC-ul proprietarului. Pentru 800 cadre 640×360 H.264, DirectShow cu LAV Video din K-Lite Mega 20.3.0 a încheiat redarea accelerată în Null Renderer în 7,615 s. Media Foundation a furnizat 800 cadre NV12 în 4,417 s. FFmpeg spre null a durat 1,650 s. Sunt măsurători de decodare cu inițializare și ieșiri diferite. Niciunul dintre cele două trasee Windows nu a demonstrat un avantaj pentru comparație. Testul sursă este în tools/decoder_trial.cpp.

Pe 12 clipuri sintetice de 8 s, Parțială Rapid, prima rulare și reluarea au durat 2,61 / 1,33 s la 4 simultan, 2,23 / 1,06 la 6 și 1,98 / 0,94 la 8. Toate cele 12 semnături au fost reutilizate. La 320×240, 25 fps, 130 s, Rapid a durat 0,552 și 0,403 s cu PyAV, 1,054 și 0,818 s cu FFmpeg. Într-un test separat cu scrierea ferestrelor, Rapid a durat 0,891 s pentru PyAV și 0,572 s pentru FFmpeg. Reluarea ferestrelor a durat 0,072 s. Comparația semnăturilor la 176×144 și 320×240 a dat egalitate la cele trei viteze. Prima încărcare PyAV a inclus o întârziere de 26,984 s. Nu extrapolați aceste durate la o colecție de pe un disc extern.

Plan înainte de implementare. Testez PyAV cu o singură deschidere pe clip, Media Foundation și DirectShow cu LAV pe fișiere temporare. Cer egalitate de cadre RGB, semnături și rezultate înainte de activare. Reutilizez numai ferestre cu poziție și rată compatibile. Testez reglarea paralelismului prin debit măsurat și plafonul live. Livrare locală după verificarea executabilului.
