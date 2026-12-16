# Media Toolkit — plan preliminar de validare

2026-12-08. Acest document definește criteriile de acceptare pentru cerințele aprobate. Regresiile executate, rezultatele și limitele lor sunt consemnate în [checkpoint-ul Windows](WINDOWS_IMPLEMENTATION.md) și [jurnalul de progres](DECISIONS_AND_PROGRESS.md). **Acceptarea finală pe hardware-ul țintă nu este încă realizată.** Pragurile cantitative se aprobă după măsurarea hardware-ului țintă.

## Fixture-uri
Generează media originale/sintetice licențiate, cu rezultate cunoscute: clipuri identice binar, recodate, trunchiate, secvențe parțial comune, crop/rotation/mirror/culoare/watermark, rezoluții și FPS diferite, fotografii modificate, fișiere unice asemănătoare fără a fi duplicate. Formate suportate și nesuportate, media cu/pierdut audio, VFR, container/index defect/trunchiat, imagini corupte, fișiere ne-media, fișiere fără permisiune, denumiri unicode/lungi și coliziuni. Nicio utilizare de media privată fără consimțământ.

## Acceptare per modul
| Modul | Verificare obligatorie |
|---|---|
| Duplicate Video | Rapid/Medie/Strict; duplicate exacte separate de probabile; clipuri cu lungimi diferite; toate exemplarele grupului mutate; _a/_b/_ab/_c; unice numerotate; recall/precision măsurate; fără falsă corupție |
| Duplicate Photo | Identice și similare transformate; naming Foto și criteriul foto aprobat; toate exemplarele mutate; restart/undo |
| Media Sorter | Preview/zoom/player/cadre, click/tastă destinație, creare/selectare/redenumește/ștergere folder și fișier, skip/undo/precedent, reluare, schimbare folder sursă fără destinații moștenite; colecții foarte mari fără blocaj |
| Video Converter | Un singur job activ, coadă, rezultate valide și setări, păstrează extensii și nume _Converted; originalul mutat doar după succes; remux fără pierdere unde aplicabil; erori/insufficient disk fără pierdere |
| File Analyzer | Doar format/rezoluție/durată/FPS; categorii și limite de durată; VFR/necunoscut, mutare automată și undo |
| Thumbnail Fixer | Diagnostic, remux înainte de reconversie; Originale/Fixate și Corupte comun; afișare miniatură verificată pe platforma reală, nu doar validarea fișierului |
| Video Cut | Păstrare/eliminare interval, început/sfârșit fix, detectare intro comun/model, precizie cadru verificată la limite/keyframe/VFR, sincron audio |
| Frame Extractor | Toate cadrele valide, secțiune, interval, PNG/JPG/WebP, rezoluție, număr/ordine, fișier deteriorat parțial, disc insuficient |
| Video Repair | Diferite tipuri defecte, recuperare completă/parțială/zero, clip de referință, audio/cadre, original intact; rezultate verificate |
| Video Enhance | Fiecare filtru, preview scurt comparativ, upscale/FPS, evaluare artefacte și compatibilitate CPU; AI doar după test, stabilitate pe hardware modest |

## Teste transversale de regresie
- Folder Corupte unic pe fiecare sursă și reutilizat între module; nu confunda erori de acces/codec cu fișiere corupte.
- Fixture cu orice nume de fișier periculos sau neobișnuit; fără injecție în comenzi.
- Coliziuni destinație, schimbare externă a fișierului, permisiuni retrase, fișiere ocupate, volum detașat, lipsă spațiu, crash/restart/pauză/anulare în fiecare etapă a unei mutări/conversii.
- Undo mutare, redenumire, ștergere după restart, inclusiv conflict de destinație. Nu șterge originalul la eșec. Verifică hash-ul originalelor și validitatea rezultatului înainte de succes.
- Sute/mii și, când fezabil, zeci de mii de fișiere; CPU, RAM, disk I/O, timpul de scanare, costul comparării, UI/latency și costul jurnalului undo. Nu permite procesare paralelă de joburi intensive, indiferent de profil.
- Windows: i7-870/24 GB/GT 420 sau test echivalent, apoi test real pe PC-ul țintă; compatibilitatea binarelor și fallback CPU. Android: permisiuni, SAF, fișiere mari, lifecycle/background, interacțiuni tactile, temperatură, baterie, stocare și oprire.
- Teste offline, fără rețea și fără servicii plătite. Audit licențe, vulnerabilități, artefacte de instalare/upgrade și integritate.

## Etape de dezvoltare și acceptare (Windows autorizat; Android și release rămân amânate)
P0: finalizarea specificației și deciziilor deschise, audit hardware/tehnologii/licențe, benchmark de fezabilitate.
P1: motor comun, jurnal fișiere/undo, scanare incrementală, UI de bază, coadă și profiluri.
P2: Duplicate Video/Photo, Media Sorter, File Analyzer.
P3: Video Converter, Thumbnail Fixer, Video Cut și Frame Extractor.
P4: Video Repair, Video Enhance, fallback și benchmark.
P5: paritate Windows/Android, regresii complete, măsurători pe dispozitive, semnare și pachete; release numai după aprobarea aplicabilă și verificări.

Nu declara nicio etapă terminată doar pentru că există cod sau CI verde pe un mock.

## Acceptare suplimentară — utilizare concomitentă PC (2026-12-12)
Pe PC-ul proprietarului, testează scanare mare, hash, conversie, extragere cadre și Enhance în profilurile Economic/Echilibrat/Maxim cu redare Netflix sau video browser simultan. Observă fluiditatea, input UI, presiunea RAM/paginarea, încărcarea CPU/GPU, disc și timpii de anulare; consemnează rezultatele și revizuiește bugetele. Nu sacrifica precizia sau calitatea configurată. Aproximativ 90% consum disponibil este acceptabil, nu o garanție de utilizare ori o limită OS verificată. Durata mare este acceptabilă dacă sistemul rămâne utilizabil. Verifică și pachetul cu FFmpeg pe Windows curat, fără FFmpeg în PATH, înainte de release.

## Acceptare suplimentară — AI strict offline (2026-12-13)
Înainte de activarea AI într-un pachet destinat proprietarului: verifică licențele, proveniența și SHA-256 ale modelului și runtime-ului, lipsa descărcărilor/telemetriei și a serviciilor remote; rulează inferența cu rețeaua indisponibilă, testează izolarea de rețea și accesul minim la sursele selectate, monitorizează tentativele de conexiune, confirmă că nici fișierele, nici derivatele sau metadatele lor nu părăsesc dispozitivul. Folosește numai fixture-uri sintetice în CI. Testează anularea, lipsa modelului, integritatea compromisă, fallback local, păstrarea originalului, fals pozitive și eficiența pe CPU-ul țintă. Un test offline singur nu demonstrează izolarea; consemnează separat măsurile și limitele. AI rămâne dezactivat dacă aceste condiții nu sunt verificate.


## Clarificare obligatorie — 2026-12-16: Windows pentru un singur PC

Proprietarul precizează: «Fa aplicatia doar pentru pc-ul meu» și «Nu o voi folosi pe pc-uri mai vechi». Ținta Windows este exclusiv calculatorul proprietarului (configurația raportată anterior: Intel Core i7-870, 24 GB RAM, GeForce GT 420; versiunea exactă de Windows, stocarea și configurația efectivă se confirmă prin diagnostic local). Nu se urmărește suport pentru alte PC-uri, procesoare mai vechi decât acesta, alte arhitecturi sau o matrice generală de compatibilitate. Nu se impune un plafon artificial de resurse ori dimensiune; calitatea, siguranța și utilizarea concomitentă normală rămân obligatorii. Păstrăm diagnosticul scalar ca verificare utilă pentru procesorul țintă, fără a-l transforma în proiect de suport universal; nicio dezactivare globală a optimizărilor CPU în procesarea obișnuită. Acceptarea finală se face pe PC-ul țintă, inclusiv testul de utilizare concomitentă. Pachet portabil pentru uz personal, fără lansare publică solicitată. Obligațiile de licențiere pentru orice copiere/distribuție aplicabilă rămân respectate; nu se publică binare neauditate. Android rămâne etapa ulterioară deja stabilită. Această clarificare înlocuiește orice obiectiv anterior de suport Windows generalizat.
