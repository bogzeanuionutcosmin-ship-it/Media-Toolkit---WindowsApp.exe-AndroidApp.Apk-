# Windows 84

Rezultate. Selectorul Simulare este bifat inițial la duplicate video. Jurnalul local cuprinde fiecare pereche și tipul de potrivire. Simularea blochează și carantina. Opțiunea de mutare rămâne disponibilă prin debifare. Indexul temporar folosește până la aproximativ 96 MiB de cache SQLite și jurnal temporar în RAM. Jurnalul operațiilor pe fișiere păstrează setările inițiale. În Auto, verificările MP4 de lungă durată pot elibera câte un loc pentru citire în limita profilului. Salvez și semnăturile recuperate după verificarea integrală a copiei MP4.

Pe 350 de amprente sintetice a câte 60 de eșantioane am măsurat 42,344 s inițial și 6,203 s după schimbarea SQLite, 84.000 de intrări în fiecare probă. Aceste durate includ doar indexarea și compararea sintetică. Estimarea pe fișier este etichetată în calibrare la primele 100 de fișiere, apoi depinde în continuare de distribuția duratelor.

Plan înainte de implementare. Verific folderul în mod de simulare fără mutări, inclusiv pentru Corupte. Introduc în interfață opțiunea de simulare și raport local cu perechi. Optimizez scrierile indexului temporar, păstrez confirmarea vizuală și ajustez afișarea estimării pentru începutul analizei. Măsor separat costul analizei totale și al reutilizării semnăturilor.
