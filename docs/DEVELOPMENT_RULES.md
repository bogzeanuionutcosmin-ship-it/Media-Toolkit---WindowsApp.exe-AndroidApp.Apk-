# Media Toolkit — reguli de dezvoltare, performanță și siguranță

Data: 2026-12-08. Stadiu: dezvoltare Windows autorizată de proprietar la 2026-12-08; APK Android numai după finalizarea Windows.

## 1. Reguli de coordonare
- Spec documentat înaintea implementării. Deciziile proprietarului au prioritate față de propunerile neaprobate; marchează clar datele și statutul.
- Lucru direct pe `main`, fără PR-uri/ramuri paralele inutile. Verifică HEAD înainte de lucru și înainte de scriere; fast-forward/actualizări cu protecție la concurență. Nu rescrie istoricul și nu suprascrie munca altui agent.
- După autorizarea implementării: autonomie pentru modificări normale în scopul aprobat, teste și corecții, commituri coerente și checkpoint-uri; nu cere confirmări de rutină. Procese independente în paralel numai dacă nu afectează integritatea, nu consumă resurse disproporționat și nu contrazic limita de un job media intensiv din aplicație.
- Înaintea fiecărei sesiuni consultă spec, jurnal și checkpoint, verifică ce există real în cod și nu repeta etapele validate decât când există risc de regresie.
- La blocaje: documentează cauza verificabilă, ce s-a făcut și următorii pași; continuă altă etapă independentă dacă autorizată, fără ocolirea protecțiilor.
- Niciun test simulat sau review de cod nu este dovadă de funcționare hardware. Nu marca PASS pentru teste neexecutate, skip sau eșuate. Un commit nu înseamnă release. Nu publica APK/EXE până la validările aplicabile și autorizarea de distribuție.
- Nu modifica alte repository-uri; nu transfera secrete, date sau reguli funcționale din alte proiecte.
- FREE FIRST: gratuit, offline/local, open-source unde posibil, verifică licențele de distribuție, codec/patente și compatibilitatea. Nicio cheltuială sau API plătit fără aprobare explicită.
- Proiect modular, separarea UI, motorului media, schedulerului, operațiunilor pe fișiere și testelor; nucleu comun unde fezabil și adaptoare de platformă. Nu alege tehnologia înainte de analiza documentată a fezabilității.

## 2. Hardware Windows de referință
Configurație recuperată din istoricul proiectelor (verificare fizică la începutul dezvoltării):
- Intel Core i7-870 @ 2.93 GHz, 4 nuclee/8 fire.
- RAM: 24 GB, conform configurației documentate anterior.
- NVIDIA GeForce GT 420.
- Versiunea Windows, VRAM, capacitatea și tipul de stocare rămân de măsurat.

Aplicația trebuie să fie utilă pe această configurație; nu presupune GPU modern, instrucțiuni CPU moderne, encoder hardware sau driver absent. Build-urile și bibliotecile trebuie testate pentru compatibilitate reală pe procesor, Windows și Android. Accelerare hardware detectată și verificată în runtime, cu soluție CPU când nu este disponibilă.
Android: toate 10 module, cu optimizare pentru memorie, baterie, căldură, limite de fundal/stocare/permisiuni; cerințele hardware minime și dispozitivul de test urmează să fie stabilite.

## 3. Performanță aprobata
Profiluri Economic, Echilibrat (implicit), Maxim; reglaje CPU/threads/cache/baterie se stabilesc prin benchmark. O singură operațiune media intensivă activă la un moment dat; celelalte așteaptă. Coada reține starea, admite pauza/anularea sigură, gestionează spațiul și nu înfundă sistemul.
- Scanare incrementală și streaming; eșantionare/cascade de analiză, cache mic, reutilizarea semnăturilor când fișierul nu s-a schimbat.
- Evită compararea brută a tuturor perechilor din colecții mari acolo unde indexarea candidaturilor poate reduce costul. Nu elimina candidați cu durate diferite doar după durată.
- I/O secvențial și limitat, fără copiere inutilă a datelor, UI independentă de joburi. Nu încărca tot folderul în RAM; virtualizează lista și previzualizarea. Măsoară timpii, memoria, I/O și recepția inputului, inclusiv cu mii de fișiere.
- Jurnalul undo trebuie să fie compact și cu cost redus. Nu recodifica, reciti, copia sau calcula hash complet inutil doar pentru undo al unei mutări locale.

## 4. Siguranța fișierelor și undo — cerințe și proiectare propusă
Cerință aprobată: undo pentru mutare, redenumire și ștergere, recuperabil inclusiv după repornire, dacă nu îngreunează analiza. Eficiența nu justifică pierderea irecuperabilă de date.
Propunere de contract:
- Jurnal local persistent cu ID operațiune, tip, sursă/destinație, stări (planificat, executat, confirmat, anulat/eșuat), identificare fișier și date minime pentru verificări; înregistrare înainte de efect; batch commit sigur pentru operații mici.
- Mutările în același filesystem: rename/move sigur în loc de copiere, unde suportat. Între volume/providers: copie în destinație temporară, confirmare integritate, finalizare, apoi eliminarea sursei; dacă apare eroare păstrează sursa. Nu elimină ținta altui proces.
- Înaintea redenumirii în masă detectează conflicte, inclusiv Windows case-insensitive și nume existente; rezervare/plan intermediar sigur pentru permutări. Numele de fișier este date, nu comandă shell. Nu urmărește symlink-uri/alias-uri în mod distructiv fără contract.
- Delete File/Folder: coș de reciclare sau carantină recuperabilă cu confirmare adecvată pentru folder ne-gol. Nu se promite undo pentru o ștergere fizică externă. Retenția și ștergerea definitivă rămân de aprobat. Fără copii inutile, dar unde sistemul impune copierea pentru recuperare, măsoară și afișează costul.
- Undo nu suprascrie un fișier creat/modificat între timp; raportează conflictul și oferă rezoluție sigură. Recuperează tranzacții întrerupte la pornire fără dublarea mutărilor.
- Fișiere temporare separate de surse și rezultate, curățare predictibilă fără eliminarea originalelor.
- Destinațiile generate (Duplicate exacte/probabile, Corupte, rezultate, Originale/Fixate) nu reintră accidental în aceeași scanare. Pentru detectarea unor rezultate vechi, definiție documentată la proiectarea tehnică.
- Respectă permisiunile Windows/Android; nu escalada accesul și nu încărca fișierele media sau datele private în cloud implicit. Loguri fără conținut media/secrete; locații locale și nume numai cât necesită recuperarea.
- Corupție confirmată ≠ lipsa suportului. Fișierele aflate în uz sau temporar inaccesibile se lasă în loc și sunt raportate.

## 5. Release și continuitate
Pe fiecare etapă: cerințe → decizie → implementare autorizată → teste → remediere → commit → documentare. Versiunile stabile și datele utilizatorului trebuie protejate. Verifică release artifacts, integritate, licențe, semnare, instalare/upgrade și dezinstalare înainte de distribuție. Cheia Android release trebuie păstrată pentru actualizări; nu publica secrete în repo. Detaliile pipeline, update și distribuție sunt încă deschise.

## 6. Prioritate actualizată de proprietar — 2026-12-12
- Eficiența, precizia și calitatea rezultatelor au prioritate față de minimizarea dimensiunii pachetului. Nu există un plafon artificial de dimensiune (chiar și 5 GB este acceptabil dacă dependențele aduc beneficii reale).
- Este acceptabilă utilizarea resurselor PC-ului până la aproximativ 90% când sunt disponibile; acesta este un obiectiv flexibil, nu un prag garantat de CPU. Nu se compromite utilizarea normală a calculatorului: procesarea poate dura inclusiv 10 ore dacă utilizatorul poate viziona Netflix concomitent fără blocaje. Nu presupune că Netflix poate fi identificat sau măsurat automat; se verifică prin test real.
- Folosește priorități de fundal, control CPU/RAM/I/O, adaptare la presiunea resurselor, fallback CPU și accelerare hardware/AI locală atunci când beneficiază calitatea și este validată. Nu scădea automat nivelul Rapid/Medie/Strict sau calitatea exportului pentru a economisi resurse. Menține o singură conversie/lucru media intensiv simultan. Pachetul Windows trebuie să includă dependențele media compatibile, cu licențe și proveniență verificate; fără instalare separată pentru utilizator la versiunea finală.
- Implementarea și criteriile de verificare sunt distincte de obiectiv: testele CI nu demonstrează fluiditate Netflix ori performanță pe hardware-ul țintă.

## 7. Contract obligatoriu de confidențialitate AI (2026-12-13)
- AI funcționează exclusiv pe dispozitiv și offline, fără upload, API remote, telemetrie, crash-report extern, sincronizare, acces remote, servicii de ascultare în rețea sau transmiterea datelor derivate. Nu accesa fișiere din afara surselor selectate, a destinațiilor autorizate, a datelor de stare și a resurselor strict necesare funcționării.
- Modelele sunt resurse locale verificate prin SHA-256 și proveniență/licență; nu executa cod furnizat de modele, nu încărca formate de serializare care execută cod arbitrar, nu folosi opțiuni trust_remote_code, auto-download sau fallback cloud. Nu utiliza modele sau biblioteci cu telemetrie necontrolabilă. Pregătirea dependențelor în dezvoltare nu implică acces la fișierele utilizatorului.
- Proiectează separarea workerului AI, accesul minim necesar la fișiere, blocarea traficului de rețea pentru acesta prin mecanisme OS verificabile unde fezabil și testarea refuzului de acces. Nu pretinde că lipsa unui apel HTTP în cod este o izolare OS. Dacă protecțiile și validarea necesare lipsesc, funcția AI rămâne indisponibilă, fără degradarea modulelor clasice. Nu modifica firewallul sistemului fără autorizare separată.
- Rapoarte, cache, embeddings, cadre temporare și rezultate exclusiv locale, fără date personale în CI. Testele folosesc fixture-uri sintetice. Fișierele temporare rămân sub controlul aplicației și se curăță sigur; nu promite protecție împotriva altor programe sau a accesului administratorului OS.


## Clarificare obligatorie — 2026-12-16: Windows pentru un singur PC

Proprietarul precizează: «Fa aplicatia doar pentru pc-ul meu» și «Nu o voi folosi pe pc-uri mai vechi». Ținta Windows este exclusiv calculatorul proprietarului (configurația raportată anterior: Intel Core i7-870, 24 GB RAM, GeForce GT 420; versiunea exactă de Windows, stocarea și configurația efectivă se confirmă prin diagnostic local). Nu se urmărește suport pentru alte PC-uri, procesoare mai vechi decât acesta, alte arhitecturi sau o matrice generală de compatibilitate. Nu se impune un plafon artificial de resurse ori dimensiune; calitatea, siguranța și utilizarea concomitentă normală rămân obligatorii. Păstrăm diagnosticul scalar ca verificare utilă pentru procesorul țintă, fără a-l transforma în proiect de suport universal; nicio dezactivare globală a optimizărilor CPU în procesarea obișnuită. Acceptarea finală se face pe PC-ul țintă, inclusiv testul de utilizare concomitentă. Pachet portabil pentru uz personal, fără lansare publică solicitată. Obligațiile de licențiere pentru orice copiere/distribuție aplicabilă rămân respectate; nu se publică binare neauditate. Android rămâne etapa ulterioară deja stabilită. Această clarificare înlocuiește orice obiectiv anterior de suport Windows generalizat.

## Regim de predare Codex — 2026-12-17
Proprietarul cere explicit lucru autonom, fără pauze voluntare, fără confirmări de rutină și fără rapoarte intermediare. Continuă sarcinile independente când una necesită acces extern, documentează intern în Git și emite raport unic la încheierea execuției. Nu ocoli restricțiile instrumentelor, nu promite lucru în fundal, nu marca teste neexecutate PASS. Misiune și backlog: docs/CODEX_MISSION.md și docs/CODEX_HANDOFF_2026-12-17.md.
