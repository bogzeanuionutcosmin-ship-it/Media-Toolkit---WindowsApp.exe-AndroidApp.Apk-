# MEDIA TOOLKIT — Specificație funcțională oficială

Data: 2026-12-08. Revizia 0.1. Stadiu: **implementare Windows autorizată la 2026-12-08; Android după finalizarea Windows**.
Sursă: cerințele proprietarului și alegerile 1–16 aprobate la 2026-12-08. Regulile de siguranță propuse pentru detaliile nedefinite sunt marcate ca principii de proiectare, nu ca implementări sau teste.

## 0. Scop și interfață

Aplicație multimedia locală, fără abonamente sau servicii plătite obligatorii, Windows EXE și Android APK. Ambele versiuni trebuie să ofere aceleași zece module; interfețele și metodele de procesare se adaptează hardware-ului și permisiunilor sistemului de operare. Fără dependență de servicii cloud; internetul nu este necesar pentru operațiunile locale. 

La pornire, meniu principal cu cele zece utilitare independente:
1. Duplicate Video
2. Duplicate Photo
3. Media Sorter
4. Video Converter
5. File Analyzer
6. Thumbnail Fixer
7. Video Cut
8. Frame Extractor
9. Video Repair
10. Video Enhance

Designul final, limbile interfeței, pictogramele și framework-urile rămân de stabilit. Niciun modul nu trebuie să presupună că toate fișierele sunt de același format sau valide.

### Reguli transversale aprobate
- Selecție de fișiere/foldere adaptată fiecărui modul. Windows acceptă directoare locale accesibile; Android folosește accesul acordat de utilizator prin mecanismele platformei. Nu se ocolesc permisiunile.
- Un singur subfolder `Corupte` în **fiecare folder sursă**, comun tuturor modulelor și ambelor tipuri media. Dacă există, reutilizare; dacă lipsește, creare numai când este necesar. Fără subfoldere Corupte independente pe module.
- Fișiere realmente corupte se mută în acest folder; un format neacceptat, fișier criptat, lipsa permisiunii, eroare de I/O tranzitorie sau lipsa decodorului nu înseamnă automat corupție.
- Profiluri Economic, Echilibrat (implicit), Maxim; o singură operațiune multimedia intensivă simultan, restul în coadă.
- Jurnal persistent de operațiuni pentru anularea mutărilor, redenumirilor și ștergerilor și după repornire, cu impact minim asupra analizei. Fără copierea întregului fișier doar pentru a anula o mutare pe același volum. O ștergere recuperabilă necesită coș sau carantină, nu eliminare definitivă.
- Nu suprascrie alte fișiere în tăcere, nu pierde originalul la eșec. Pentru transformări, finalizează și verifică rezultatul înainte să muți originalul sau să raportezi succes.
- Afișează progres, stare, erori și posibilități de anulare/pauză unde tehnic implementabile în siguranță. Nu pretinde că fișierul a fost reparat când s-a recuperat doar o parte.

## 1. Duplicate Video

### Flux aprobat
1. Utilizatorul selectează folderul sursă.
2. Aplicația inventariază fișierele video și detectează caracteristici, independent de extensie când este fezabil. Scanarea nu modifică un fișier până nu poate înregistra sigur redenumirea/mutarea.
3. Utilizatorul alege analiza Rapid, Medie sau Strict.
4. Se analizează și se identifică automat grupurile de duplicate, inclusiv videoclipuri cu durate diferite.
5. În timpul analizei, pe măsură ce grupurile sunt stabilite în siguranță, fișierele se redenumesc și se mută automat în subfoldere ale sursei: `Duplicate exacte`, `Duplicate probabile`, `Corupte`. **Toate fișierele din grup (nu doar exemplarele inferioare) se mută în folderul de duplicate corespunzător.** Nu se creează obligatoriu subfolder separat pentru fiecare grup.
6. Fișierele unice rămân în sursă, redenumite conform regulii de numerotare. Raport final: fișiere analizate, grupuri exacte/probabile, unice, corupte, inaccesibile/nesuportate și erori.

### Niveluri aprobate
- Rapid: dimensiune, durată, metadate, hash și câteva cadre reprezentative; eșantionare redusă, prioritizarea costului mic.
- Medie: mai multe cadre distribuite pe durata clipurilor și comparație vizuală mai extinsă.
- Strict: analiză vizuală aprofundată și aliniere de secvențe comune între clipuri cu durate, rezoluții sau formate diferite; consum mai mare, dar limitat prin profilul de performanță.
- Toate modurile caută și clipuri cu lungimi diferite. Niciun mod nu garantează detecție perfectă.

### Tipuri de asemănare aprobate
Detectarea redimensionării, compresiei, crop-ului, oglindirii, rotației, schimbărilor cromatice, watermark-ului, tăierii/scurtării, conversiei în alt format. Aceste transformări intră la **Duplicate probabile**, nu la duplicate identice. Metodele exacte, pragurile, scorurile de încredere și optimizarea lor se stabilesc după prototipuri/benchmark-uri pe fixture-uri, cu evaluarea fals pozitivelor.
Principiu conservator propus: identitate binară verificată prin dimensiune + hash complet și, dacă necesar, comparare octeți pentru categoria exactă; similaritatea de conținut (chiar foarte mare) fără identitate verificată rămâne probabilă. Se decide ulterior dacă există o subcategorie de echivalență vizuală completă, fără a lărgi automat categoria exactă.

### Denumiri și priorități aprobate
Toate videoclipurile eligibile primesc nume `Video1`, `Video2`, etc.; se păstrează extensia reală/conținerea, fără conversie implicită. Grupul folosește același număr:
- `Video1_a.ext`: exemplar cu cea mai bună calitate.
- `Video1_b.ext`: exemplar cu durata cea mai mare.
- `Video1_ab.ext`: **dacă același exemplar este simultan cel mai bun calitativ și cel mai lung**.
- Celelalte: `Video1_c.ext`, `Video1_d.ext`, `Video1_e.ext` etc. Dacă există _ab, continuarea începe la _c conform deciziei 3B.
- Când calitatea, durata și dimensiunea sunt egale, nu contează care exemplar este _a și _b; ordinea poate fi deterministă pentru reproductibilitate. Nu inventa un criteriu de calitate doar pe baza mărimii fișierului.
- Exemplarele unice: `VideoN.ext`, fără sufix de duplicat.
- Se păstrează numele anterior în jurnal, se evită coliziunile, se verifică destinația; operațiunile întrerupte trebuie să fie recuperabile. Pentru două grupuri separate, nu se reutilizează același identificator în aceeași sesiune.

Rămân de stabilit formula exactă de calitate (rezoluție, bitrate, FPS, artefacte etc.), tratarea egalităților parțiale, ordinea de numerotare/reanaliza, separarea grupurilor cu relații ne-tranzitive și strategia pentru foldere imbricate. Nu se sacrifică date pentru optimizare.

## 2. Duplicate Photo

Aceeași logică generală ca Duplicate Video, adaptată imaginilor: selectare și scanare folder sursă, nivelurile Rapid/Medie/Strict, duplicate exacte/probabile, detecția imaginilor modificate (rezoluție, compresie, crop, oglindire, rotație, culori, watermark, conversie format), mutarea tuturor exemplarelor grupurilor și folderul Corupte comun.
Denumiri `Foto1.ext`, `Foto2.ext` etc., iar grupurile `Foto1_a.ext`, `Foto1_b.ext`, `Foto1_c.ext` etc., cu _a pentru cea mai bună calitate. Fotografiile obișnuite nu au durată video: criteriul fotografic echivalent pentru _b/_ab nu a fost stabilit explicit; nu implementa o durată sau o formulă arbitrară. Decide înaintea implementării pe baza rezoluției/criteriilor de departajare, cu proprietarul. Păstrează extensia și jurnalul pentru undo. Imaginile animate și fotografiile cu date neobișnuite necesită specificație de clasificare.

## 3. Media Sorter

### Flux aprobat
- Alege folderul sursă. Interfața este împărțită: aproximativ jumătate preview foto/video, cealaltă jumătate controalele și lista folderelor destinație.
- Creează folder: implicit subfolder al folderului sursă. Se pot selecta și foldere existente ca destinații.
- Șterge folder, redenumește folder, șterge fișier, Skip File, Undo Move, Undo Delete, întoarcere la fișierul anterior.
- Pentru fiecare folder destinație, utilizatorul atribuie o tastă rapidă. O apăsare de tastă sau click pe folder mută imediat fișierul afișat, îl înregistrează în jurnal și afișează următorul.
- Când se schimbă folderul sursă, lista de destinații și asocierile de taste ale sursei anterioare nu se transferă automat; utilizatorul creează ori alege alte foldere. Sesiunea proprie poate fi reluată.
- Redare video în preview, zoom fotografie, derulare cadru cu cadru, preîncărcarea următorului fișier, contoare sortate/rămase, salvare sesiune, taste rapide configurabile inclusiv Skip, Delete, Undo.
- Android: aceleași acțiuni accesibile prin controale tactile; tastele fizice pot fi acceptate dacă există, fără a impune tastatură.

### Performanță obligatorie pentru colecții mari
Nu încărca toate imaginile, miniaturile sau clipurile integral în RAM. Enumerare incrementală, UI virtualizată/paginată, previzualizare la cerere și cache limitat, prefetch numai pentru următorul fișier/număr mic, eliberare de resurse vechi. Operațiunile de mutare locală rămân cât mai rapide și nu așteaptă decodarea colecției întregi. Fișierele deja mutate în destinațiile aceleiași sesiuni nu reintră automat în coadă. La schimbarea sursei, anulează operațiile de preview ale sesiunii anterioare fără să pierzi jurnalul sigur.

## 4. Video Converter

- Selectarea unui singur fișier sau a unui folder.
- Conversie între formate, în limita formatelor, codec-urilor și containerelor citibile/scriibile gratuit și compatibile cu dispozitivul. Ținta este compatibilitate cât mai largă; nu promite literalmente orice combinație fără decodor/encoder disponibil sau licență.
- Exact o conversie video activă; restul în coadă. Pauză/anulare, reluare fezabilă, stări distincte și raport pentru fiecare fișier. Nu porni automat conversii grele în paralel.
- Setări: format țintă, rezoluție, FPS, codec video/audio, calitate, țintă aproximativă de dimensiune și păstrarea calității originale unde este posibil.
- Implicit calitate maximă posibilă **fără mărirea artificială a rezoluției**. Remux/copie flux fără recomprimare când este compatibil și nu contrazice setările. Encoder lossy nu garantează păstrarea fără pierdere a calității.
- Folder de rezultate creat automat pe Desktop (Windows) sau destinație aleasă manual; pentru Android, destinație echivalentă accesibilă utilizatorului, fără presupunerea existenței Desktopului.
- După conversie reușită și verificată, rezultatul și originalul **sunt mutate împreună în folderul creat/ales**. Rezultatul păstrează numele originalului plus `Converted` înaintea extensiei: `Nume_Converted.mp4` (separatorul este o convenție propusă).
- Originalul nu este mutat în folderul de rezultate înainte de validarea conversiei. Dacă sursa este realmente coruptă, mutare în Corupte comun, nu într-un folder duplicat. Erorile de codec/configurare nu sunt corupție.
- Nu suprascrie destinații existente; rezolvarea coliziunilor și verificarea copiei între volume sunt obligatorii.

## 5. File Analyzer

Selectează folderul sursă, apoi unul dintre moduri; creează automat subfoldere după categoriile detectate și mută fișierele.
- Format (subfolder per format detectat).
- Rezoluție/calitate (subfolder per rezoluție detectată).
- Durată video: 0–1 minut; 1–5 minute; 5–10 minute; peste 10 minute. Convenție propusă pentru a evita suprapuneri: <=60 s; >60 și <=300 s; >300 și <=600 s; >600 s.
- FPS (subfolder per frecvență detectată; pentru VFR și valori fracționare se documentează convenția).
Doar aceste patru moduri, conform deciziei 8. Dimensiunea, codec, data, orientarea și prezența audio NU se adaugă ca moduri de sortare în această revizie. Măsurarea lor internă pentru alte module rămâne permisă.
Fișiere cu informație necunoscută nu se forțează într-o categorie greșită; se semnalează. Fotografii fără durată/FPS nu se clasifică arbitrar.

## 6. Thumbnail Fixer

- Selectare folder sursă și identificare videoclipuri ale căror miniaturi nu se afișează corect.
- Diagnostic diferențiat: container/fișier, compatibilitate codec, miniatură/decodare, problemă de indexare/cache sau platformă. Nu confunda o miniatură lipsă cu fișier corupt.
- Prima metodă: remediere fără recomprimare și fără pierdere de calitate, unde posibil (de exemplu remux/index/metadate compatibile).
- Reconversie numai dacă prima metodă nu rezolvă problema, cu informarea utilizatorului asupra pierderii de calitate/compatibilității.
- Separate `Originale` și `Fixate`; fișierele realmente deteriorate se mută în Corupte comun. Originalul rămâne recuperabil.
- Testul de acceptare trebuie să verifice miniaturile în mediul real vizat (Windows Explorer / Android media/gallery disponibilă); succesul unui remux nu demonstrează singur afișarea miniaturii. Sistemul de operare și aplicații terțe își pot genera/cache-ui propriile miniaturi.

## 7. Video Cut

- Previzualizare și navigare video, selectarea manuală a începutului/sfârșitului cu precizie la nivel de cadre, păstrează sau elimină secțiunea selectată.
- Tăiere automată după durată introdusă manual de la început și/sau sfârșit.
- Detectare automată a intro-urilor pe baza secvențelor comune între clipuri; alternativ utilizatorul selectează un clip sau fragment model. Ambele metode aprobate.
- Precizia cadrului trebuie verificată pe rezultat, inclusiv cu fluxuri care nu pot fi tăiate exact doar prin keyframe. Copiere fără recodare unde rezultatul îndeplinește precizia; recodare unde necesar, afișând compromisurile.
- Procesare în coadă; fără suprascrierea originalului. Tratamentul mai multor intervale, audio sincron, VFR, denumirea și destinația rezultatelor trebuie concretizate în proiectarea tehnică.
- Detectarea intro-ului nu presupune eliminarea automată a unei secvențe ambigue fără posibilitate de verificare/recuperare; false-positive trebuie testate.

## 8. Frame Extractor

- Extrage **toate cadrele** video, inclusiv cadrele recuperabile din videoclipurile corupte, în folder cu numele fișierului sursă (fără extensia video, cu protecție la coliziuni).
- Moduri suplimentare: un cadru la fiecare secundă sau interval configurabil; extragere din secțiunea selectată.
- Formate PNG, JPG, WebP; păstrarea rezoluției originale.
- Verificare/estimare prealabilă a spațiului disponibil, progres și oprire controlată când spațiul este insuficient.
- Scrie incremental pe disc, fără acumularea tuturor cadrelor în RAM. Nume deterministe de cadre, păstrează ordinea/timestamp-ul când disponibil, raport pentru cadrele imposibil de decodat și procesarea parțială.
- Fișierele sursă rămân intacte. Dacă sunt mutate în folderul Corupte comun, jurnalul păstrează relația cu rezultatele. Nu promite recuperarea cadrelor care nu mai există fizic.

## 9. Video Repair

Utilizează succesiv metode gratuite compatibile cu hardware-ul, după diagnostic; alege metoda în funcție de defect, nu doar după extensie. 
- Repararea containerului, reconstruirea indexului și metadatelor.
- Recuperarea secvențelor intacte; recuperarea audio unde posibil.
- Reparare cu un clip funcțional de referință când metoda o permite și utilizatorul îl pune la dispoziție.
- Dacă repararea completă eșuează, încearcă recuperarea parțială a fluxurilor și extragerea cadrelor recuperabile.
- Originalul **nu este suprascris**; porțiunile lipsă nu sunt inventate drept date originale. Fișierele cu defecte reale rămân în Corupte comun, iar rezultatul se scrie separat.
- Raport distinct: reparat complet și verificat, recuperat parțial cu limite, nerecuperabil sau diagnostic incert. Nu declara succesul doar pentru că fișierul poate fi deschis.
Lista bibliotecilor și metodelor definitive necesită test practic gratuit pe hardware-ul țintă. Nu toate defectele sunt reparabile.

## 10. Video Enhance

Funcții independente și combinabile unde sunt fezabile gratuit:
- reducere zgomot;
- reducere pixelare și artefacte de compresie;
- îmbunătățire claritate;
- corecție culori;
- stabilizare;
- luminozitate și contrast;
- creșterea rezoluției;
- creșterea FPS;
- îmbunătățire AI locală dacă hardware-ul permite.

Preview comparativ înainte/după pe o secvență scurtă, cu selecția parametrilor înainte de procesarea întregului clip. Se măsoară timpul estimativ și resursele, un singur job greu simultan. Algoritmii convenționali compatibili CPU constituie baza; AI/GPU sunt capabilități detectate, nu condiții de funcționare. Funcțiile grele necesită benchmark și fallback; pe dispozitive fără suport se prezintă limita clar, fără a pretinde că sunt active.
Păstrează originalul, exportă rezultatul separat; informația lipsă nu poate fi recreată fidel garantat, upscale/interpolare pot produce artefacte.

## 11. Decizii încă deschise, fără implementare anticipată
- Definirea exactă a calității, pragurilor și grupării pentru Duplicate Video/Photo, criteriu foto pentru _b/_ab, scanare recursivă și excluderi, numerotare repetabilă la rescannare.
- Interfața finală, limbile, designul, framework, biblioteci/codecuri, licențe, versiunile minime de Windows/Android, ABI/CPU, capacități GPU, semnare/distribuție/update.
- Structura exactă a folderelor pentru rezultate nedefinite, comportamentul folderelor ne-goale la Delete, convenții de coliziuni, retenția jurnalului și coșului/carantinei; nu se fac ștergeri definitive implicit.
- Pragurile pentru performanță și spațiu, setările exacte de encoding, formate suportate concret, reguli de reluare pe platforme.
- Criterii de acceptare măsurabile și fixture-uri; validarea pe hardware real este obligatorie înainte de release.

Referințe: [reguli de dezvoltare](DEVELOPMENT_RULES.md), [plan de validare](VALIDATION_PLAN.md), [jurnal de decizii](DECISIONS_AND_PROGRESS.md).

## 12. Clarificare obligatorie a priorităților — 2026-12-12
Proprietarul acceptă pachete mari (inclusiv 5 GB) și folosirea resurselor până la aproximativ 90%, dacă aplicația nu blochează PC-ul. Calitatea și eficiența au prioritate; este acceptabilă o procesare de 10 ore cu redare Netflix concomitentă. Profilul Echilibrat rămâne implicit, o singură operațiune intensivă simultan, fără degradare automată a preciziei sau calității din cauza încărcării. Distribuția finală Windows va include motorul multimedia și dependențele necesare, după verificarea compatibilității și licențelor. Vezi secțiunea 6 din regulile de dezvoltare. Android rămâne ulterior.

## 13. Confidențialitate AI — condiție obligatorie aprobată la 2026-12-13
Proprietarul aprobă evaluarea și integrarea AI local pentru Duplicate Video/Photo, Video Enhance și, unde justificat, reconstrucție vizuală aproximativă în Video Repair, exclusiv dacă nu transmite extern fișierele și nu acordă nimănui acces la acestea. Inference offline pe dispozitiv, fără cont, API/cloud, telemetrie, încărcare media, transmiterea numelor/căilor, hash-urilor, embeddings, cadrelor sau metadatelor. Fără server de acces la media, endpoint remote sau acces la colecții nealese. Modelele și dependențele se pregătesc separat de procesarea fișierelor; nicio descărcare automată în runtime. AI este opțional, cu fallback clasic local; modelele efective necesită verificarea licenței, provenienței, integrității și compatibilității hardware. Nu folosi inferența AI ca unică dovadă pentru mutări automate ori corupție; reconstrucția generativă se marchează clar ca aproximare, cu original păstrat. Nu este autorizată integrarea de servicii externe pentru procesarea media.


## Clarificare obligatorie — 2026-12-16: Windows pentru un singur PC

Proprietarul precizează: «Fa aplicatia doar pentru pc-ul meu» și «Nu o voi folosi pe pc-uri mai vechi». Ținta Windows este exclusiv calculatorul proprietarului (configurația raportată anterior: Intel Core i7-870, 24 GB RAM, GeForce GT 420; versiunea exactă de Windows, stocarea și configurația efectivă se confirmă prin diagnostic local). Nu se urmărește suport pentru alte PC-uri, procesoare mai vechi decât acesta, alte arhitecturi sau o matrice generală de compatibilitate. Nu se impune un plafon artificial de resurse ori dimensiune; calitatea, siguranța și utilizarea concomitentă normală rămân obligatorii. Păstrăm diagnosticul scalar ca verificare utilă pentru procesorul țintă, fără a-l transforma în proiect de suport universal; nicio dezactivare globală a optimizărilor CPU în procesarea obișnuită. Acceptarea finală se face pe PC-ul țintă, inclusiv testul de utilizare concomitentă. Pachet portabil pentru uz personal, fără lansare publică solicitată. Obligațiile de licențiere pentru orice copiere/distribuție aplicabilă rămân respectate; nu se publică binare neauditate. Android rămâne etapa ulterioară deja stabilită. Această clarificare înlocuiește orice obiectiv anterior de suport Windows generalizat.
