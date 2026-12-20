# Media Toolkit — decizii și checkpoint

Data: 2026-12-08. Ramură: main. Stadiu: **numai documentație**.

## Decizii aprobate de proprietar
| Nr. | Decizie |
|---|---|
| 1 | Rapid/Medie/Strict pentru Duplicate Video, toate includ clipuri cu lungimi diferite. |
| 2 | B — toate exemplarele grupului sunt mutate în folderul de duplicate corespunzător. |
| 3 | B — același exemplar maxim calitativ și cel mai lung primește _ab; celelalte încep de la _c. |
| 4 | Detectează și transformările vizuale, crop, oglindire, rotație, watermark, tăiere, compresie/conversie; duplicate probabile. |
| 5 | A — anulare persistentă pentru mutări, redenumiri, ștergeri, dacă nu îngreunează analiza; jurnal eficient. |
| 6 | Media Sorter cu funcțiile suplimentare propuse, inclusiv prefetch/sesiuni/hotkeys; performanță bună pentru surse foarte mari este obligatorie. |
| 7 | Video Converter: format/rezoluție/FPS/codec/calitate/mărime aproximativă și coadă; implicit calitate maximă fără upscale. |
| 8 | File Analyzer: doar FPS suplimentar la format, rezoluție și durată; celelalte moduri sugerate sunt respinse. |
| 9 | Thumbnail Fixer: remediere fără pierderi mai întâi, reconversie ulterior dacă necesară; Originale/Fixate/Corupte comun. |
| 10 | C — intro automat pe secvențe comune, intro model și durată fixă; Video Cut la nivel de cadru. |
| 11 | Frame Extractor: toate cadrele, interval și secțiune, PNG/JPG/WebP, rezoluția inițială, verificare spațiu. |
| 12 | Video Repair: metode gratuite propuse de diagnostic și recuperare, fără suprascriere original. |
| 13 | Video Enhance: filtre convenționale și AI local dacă hardware-ul permite; preview comparativ. |
| 14 | Economic/Echilibrat/Maxim; Echilibrat implicit; un job intensiv activ simultan. |
| 15 | A — un folder Corupte pentru fiecare folder sursă, comun tuturor modulelor și tipurilor media. |
| 16 | A — aceleași 10 module pe Windows și Android, optimizate per platformă. |

Decizii inițiale incluse în spec: meniu cu 10 module; redenumire VideoN/FotoN, calitate/durată și sufixe; mutarea automată a duplicatelor; sortare media prin taste/click; destinații specifice sursei; conversie 1 job și rezultatul mutat împreună cu originalul; sortare automată pe categorii; tăiere fină; cadre din clipuri chiar și corupte; repair/enhance gratuit și compatibil cu PC modest.

## Checkpoint actual
- Repository creat; inițial doar README.
- Documentația v0.1 centralizează cerințele și cele 16 alegeri.
- Hardware Windows de referință documentat: i7-870, 24 GB RAM, GeForce GT 420. Restul caracteristicilor trebuie verificate.
- Nicio implementare, nicio dependență instalată, niciun test executat, nicio distribuție.
- Deciziile rămase sunt enumerate în secțiunea 11 din spec; în special _b/_ab pentru fotografii, metricile de calitate, scanarea recursivă și detaliile UI/tehnologice. Convențiile propuse trebuie validate, nu tratate ca aprobări explicite.

## Următorul pas
Continuă numai documentarea, rafinând punctele deschise împreună cu proprietarul; stabilește compatibilitatea, arhitectura, testele și milestone-urile înainte de autorizarea implementării. Nu porni dezvoltarea pe baza acestui checkpoint fără confirmarea explicită a proprietarului.

## 2026-12-08 — autorizarea dezvoltării (înlocuiește restricția de documentare)

Proprietarul a autorizat implementarea Windows mai întâi, până la finalizare, apoi Android APK. Prioritate critică: aplicația și PC-ul rămân responsive chiar cu colecții foarte mari. Motorul de bază Windows și prima secțiune File Analyzer sunt în dezvoltare; consultați [checkpoint-ul Windows](WINDOWS_IMPLEMENTATION.md) pentru dovezi și limite. Nu considerați aplicația finalizată sau publicată.

### Windows checkpoint — milestone 2

13 local automated tests passed (including genuine FFmpeg media operations). Core UI and preliminary modules exist; see [Windows checkpoint](WINDOWS_IMPLEMENTATION.md) for all limitations. Next: Windows CI, actual visual duplicate matching and quality rules, full Media Sorter, remaining module options, tested recovery and performance. Do not start Android until Windows completion. No release yet.

### Windows checkpoint — milestone 3
Media Sorter initial flow and persisted per-source session are available in source. 15 local tests passed. All ten modules now have at least a preliminary interface with explicit outstanding functionality; do not confuse that with fulfillment of the specification. Next priority: visual duplicate analysis and large-folder benchmarks, full Windows GUI validation, remaining media features. Android still deferred.

### Windows checkpoint — milestone 4
First native Windows CI found an NTFS identifier overflow; corrected losslessly and added a regression. Local 16/16 pass; native CI re-run required. A synthetic inventory benchmark covered 25,000 files with bounded Python allocation. No claims of actual user-PC speed or full visual analysis. See [Windows implementation](WINDOWS_IMPLEMENTATION.md).

### Windows checkpoint — milestone 5
Native Windows workflow 47990199628 succeeded and retained a development EXE for corrected checkpoint 25976b2. Subsequent visual candidate prototype (read-only, all three depth choices) and local media fixtures are in progress. 18 Linux tests passed, native UI smoke added; CI revalidation needed on the new HEAD. No release. Follow-up: integrate accurate automatic probable matching, quality/renaming, full media features, real-PC testing and package dependencies.

### Windows checkpoint — milestone 6
Windows CI on 39f94fb passed 19/19 and built dev EXE (run 47990568673). Added content-based format detection and shared safe routing of empty media; local 20 pass / 1 native smoke skip. Latest CI must validate these changes. Next work remains large: accurate automatic probable grouping, all transforms/duration matching, quality/renaming, full Media Sorter playback/editing, persistent queue and robust crash recovery, complete converter/cut/repair/enhance/thumbnail behavior, actual PC compatibility and distribution. Continue Windows only; do not start APK.

### Windows checkpoint — milestone 7
Previous Windows CI 47990818825 succeeded. Integrated full automatic duplicate flow with conservative visual gates, partial-duration anchors, safe persistent move plan, quality/length roles and unique numbering, plus streamed CSV result; exact-only and read-only modes retained. Provisional ranking for photos (_b = largest byte size) and mixed family placement documented. Confirmed synthetic trimmed/resized media and safety fixtures; 100k empty-placeholder inventory verified (not actual media or hardware throughput). Remaining work: broader crop/mirror/rotation/watermark and variable-offset tests, improved quality scoring and corruption validation, real sorter playback/remaining controls, persistent/recoverable queue and all remaining conversion/cut/repair/enhance/thumbnail requirements. Windows first; no Android or final release. See [milestone 7](WINDOWS_IMPLEMENTATION.md).

### Windows checkpoint — milestone 8
Previous native validation 47992926905: 30/30 tests and development EXE successful. Added seven orientation hypotheses and bounded central crop variants without extra decoding, review-only corner-overlay/color-cast evidence, paired-band retrieval for larger collections, candidate evidence CSV and complete non-mutating plan report. Local 40 pass/1 native skip, real rendered transform fixtures and cap tests. See [milestone 8](WINDOWS_IMPLEMENTATION.md) for precise limitations and benchmarks. Next: safe journal reconciliation/resume, Media Sorter improvements and other module gaps. Windows-first remains mandatory.

### Windows checkpoint — milestone 9
Hosted milestone 8 failed one transformed shortened-video case (detected but conservatively held); no files lost. Corrected temporal coverage gate and added regression without weakening color/hash thresholds. Added locked, metadata-only journal reconciliation and explicit apply/resume of saved duplicate plans with per-run journal boundary, verified destination, conflict hold and no replay. 49 local pass/1 native skip. See [milestone 9](WINDOWS_IMPLEMENTATION.md); CI revalidation pending. Next: sorter session/action reconciliation, preview controls and remaining modules. No Android or release.

### Windows checkpoint — milestone 10
Milestone 9 native run 47998491065 passed 50/50, including the corrected shortened mirrored-video case, and created dev EXE. Sorter gained durable per-session action intent/reconciliation, identity-bound moves/deletes, safe destination key unlink, scrollable target list, video time seek/approximate FPS stepping and bounded 1–4× photo zoom. Local 56 pass/1 native skip. See limitations in [milestone 10](WINDOWS_IMPLEMENTATION.md). Next: remaining sorter playback/folder features, converter/thumbnail/repair/cut/frame/enhance completeness, persistent queue and target-hardware acceptance. No Android or release.

### Windows checkpoint — milestone 11
Milestone 10 native run 47999148864 passed 57/57 and built dev EXE. Sorter now provides embedded silent 6/10/15 FPS 420×320 playback with bounded pipe/queues and stop/pause, plus opt-in next-file preview cache (non-Economic) with cancellable prefetch and identity verification. 63 local pass / 2 native skips. See [milestone 11](WINDOWS_IMPLEMENTATION.md). Next: converter settings/verification and remaining sorter/module gaps. Android not started.

### Windows checkpoint — milestone 12
Milestone 11 hosted run 48000175490 found two Windows source-handle locks after playback stop/cancel; all other test cases passed. Corrected real-binary discovery and scoped process-tree shutdown, added immediate rename regression. Converter now has nine tested output containers, auto remux/fallback, quality/codecs/FPS/resolution/optional target size, bounded progress, complete output decode verification and collision-safe journaled original move. Per-file CSV reports; confirmed empty media to shared Corupte; ambiguous failures stay put. Native revalidation required. See [milestone 12](WINDOWS_IMPLEMENTATION.md) for limitations. Windows only; no release/APK.

### Windows checkpoint — milestone 13
Milestone 12 hosted run 48001211141 passed 77/77 and built development EXE, including corrected Windows decoder shutdown. Video Cut now indexes actual decoded PTS on disk, supports frame-exact preview and keep/remove interval, timestamp-verified MP4 output, synchronized audio handling, automatic head/tail trimming for a file/folder and batch CSV; originals remain untouched. Local 82 passed/2 native skips plus additional multi-audio/nonzero-timestamp regression passed. See [milestone 13](WINDOWS_IMPLEMENTATION.md) for precise rounding, recoding, supported stream and validation limits. Next: reviewed intro detection/removal, then remaining modules. No Android/release.

### Windows checkpoint — milestone 14
Milestone 13 native run 48003994348 passed 85/85 tests and built dev EXE. Intro screen now supports common dynamic prefix proposals and user-selected reference fragment, 2 FPS/9×9 bounded sampling, disk-backed positional paired-band index, candidate cap and ambiguity hold. Read-only scan creates CSV/SQLite; explicit reviewed application creates verified new MP4s and keeps all originals. Seven real-media/negative/saturation tests passed; full local regression 90 passed / 2 native skips, native regression pending. See [milestone 14](WINDOWS_IMPLEMENTATION.md) for limitations. Next: Frame Extractor including damaged media, Thumbnail Fixer, repair/enhance, remaining Windows acceptance. No Android/release.

Milestone 14 follow-up: native 48004748498 passed 92/92 + dev EXE. Narrow hash-gate correction (10→12 bits, unchanged RGB/temporal safeguards) addresses missed reencoded shared intro at differing resolutions/FPS; all 8 focused Intro tests pass, native rerun required.

### Windows checkpoint — milestone 15
Hosted milestone 14 follow-up 48005211026 passed 93/93 and built dev EXE. Frame Extractor now supports atomic incremental output, strict/tolerant recovery, formats/ranges/intervals and batch, actual sample-based disk estimate, reserve, streaming timestamp manifest, decoder log and partial/cancel summary. Six focused local tests passed; full/native regression pending. See [milestone 15](WINDOWS_IMPLEMENTATION.md). Windows only.

### Windows checkpoint — milestone 16
Milestone 15 hosted 48006557722 passed 99/99 and built dev EXE. Thumbnail Fixer now uses bounded native Shell thumbnail-only probe, confirmed remux/opt-in compatibility encode, verified originals/fixate and journal. Repair diagnoses confirmed damage vs uncertainty, staged tolerant remux/recode/audio/frames, optional local Untrunc reference adapter (actual tool not installed/tested), and shared Corupte with undo. Local 106 passed / 3 native skips. See [milestone 16](WINDOWS_IMPLEMENTATION.md). Native validation pending; Windows/real Explorer acceptance still outstanding.

### Windows checkpoint — milestone 17
Milestone 16 hosted run 48007168348 passed 109/109 and built dev EXE (actual Shell probe passed). Enhance now offers composable CPU filters, stabilization, resolution/FPS and optional constrained motion interpolation, bounded comparative preview and staged decoded verification; source remains untouched. Five focused real-media tests passed locally. Conventional filters only; no AI/GPU or target-PC validation. See [milestone 17](WINDOWS_IMPLEMENTATION.md). Outstanding Windows acceptance and remaining module/queue gaps are documented. No Android or release.

Milestone 17 follow-up: native 48007712402 found 5 Enhance errors from the fixed-width FFmpeg capability parser; all other 109 tests passed. Parser now recognizes typed signatures with variable flag widths, including CRLF and unflagged listings. Focused real-media tests and listing regression passed locally. Native revalidation required.

### Windows checkpoint — milestone 18
Milestone 17 correction hosted 48014043060 passed 115/115 and dev EXE. Media Sorter now supports recoverable nonempty direct-subfolder rename/deletion/undo with shared directory journal, durable mapping intent, no recursive copy/delete, protected/redirected/external folder guards, and independent Undo Move/Delete/Skip. 9 focused and 35 combined local tests passed; native validation required. See [milestone 18](WINDOWS_IMPLEMENTATION.md). Windows-only development; no release.

Milestone 18 follow-up: native 48014904156 passed 123 cases and the directory collision assertions, but teardown of that test failed with WinError 32 because its test helper did not close the SQLite session when expected load failure occurred. Explicitly close the helper on exception. Full previous local 124 tests: 121 pass / 3 native skips; native re-run pending.

### Windows checkpoint — milestone 19
Milestone 18 fix hosted 48015340847 passed 124/124 and dev EXE. Video Converter now persists jobs, source identities and per-file phases in SQLite, supports serial pause/resume across restart, waiting cancellation and CSV, and reconciles verified publication/original-move checkpoints without re-encoding or unsafe replay. Eleven focused tests passed locally; full/native regression pending. See [milestone 19](WINDOWS_IMPLEMENTATION.md). Other modules still have their prior recovery paths; actual PC testing and release remain outstanding. No Android.

### Windows checkpoint — milestone 20
Media Sorter gains persistent per-source configurable action shortcuts, collision-safe reassignment/restore, incremental inventory refresh with atomic counts and no replay of processed paths, and initial source-access validation. Six focused tests and 40 combined passed locally. Milestone 19 full local 132 passed / 3 native skips; native run pending. See [milestone 20](WINDOWS_IMPLEMENTATION.md). Windows-only.

### Windows checkpoint — milestone 21
Milestone 20 hosted 48016464622 passed 141/141 and dev EXE. Sorter now exposes optional exact PTS-based frame navigation with one temporary disk index and scoped retirement; FFplay provides optional synchronized audio/video in a separate window, stopped before sort mutations. Six focused local tests passed; actual audio hardware, full/native regression and packaging remain required. See [milestone 21](WINDOWS_IMPLEMENTATION.md).

### Windows checkpoint — milestone 22
Added offline source/frozen doctor command and UI, synthetic CPU encode/decode and actual dependency/capability report; Windows dev build script now verifies frozen EXE and creates SHA-256 manifest. Local FFmpeg setup guide and validation plan updated. No third-party media binaries redistributed, no release. Five focused diagnostic tests pass; native/frozen validation pending. Milestone 21 full local 144 pass / 3 native skips. See [milestone 22](WINDOWS_IMPLEMENTATION.md) and [portable guide](WINDOWS_PORTABLE.md).

### Windows checkpoint — milestone 23
Milestone 22 hosted 48021669018 passed 152/152 and the frozen EXE doctor (actual compiled app), produced manifest and dev artifact. Full duplicate analysis gains bounded optional LRU visual-signature cache with file/tool/depth version keys and content-anchor validation; SHA-256 exact matches still recomputed, grouping unchanged. Four focused and 25 combined local tests pass. Local synthetic six-clip rescans 4.118s cold / 0.207s warm; full/native regression pending. See [milestone 23](WINDOWS_IMPLEMENTATION.md). Windows/physical acceptance and final distribution remain open; no Android.

### Windows checkpoint — milestone 24
Milestone 23 hosted 48022471143: 156/156, frozen EXE doctor and artifact successful. File Analyzer now emits bounded streamed CSV audit with collision-safe destinations, Undo IDs, error and completion markers; rejects invalid duration/FPS metadata. Four focused tests added, not yet executed in this session. Native CI pending. Windows first; no final release/APK.

### Milestone 24 follow-up
Hosted run 48251134016: 159/160 passed; visual-cache eviction failed. Replaced wall-clock timestamps with logical access sequence, preserving schema and budgets. Added legacy-tie/restart regression. Native revalidation pending.

### Windows checkpoint — milestone 25
Milestone 24 correction hosted 48940385388 passed 161/161 and frozen dev build. Added bounded portable package integrity verifier and build gate, with five isolated local tests passing. Native regression pending. Manifest unsigned; extra files not checked. Windows only; final release and target PC acceptance pending.

### Windows checkpoint — milestone 26
Added final cancellation and diagnostic spool-limit checks to the common FFmpeg subprocess adapter, with four focused regressions. Native validation pending; no release/APK. Previous milestone CI not awaited.

### Windows checkpoint — milestone 27
Milestone 26 hosted 48943071783 succeeded: 170 tests executed, frozen doctor, 995 package files verified. Improved cancellation during mixed-directory scans and converter inventory pause, root-access error reporting; four new tests await native validation. Windows first; no release/APK.

### Windows checkpoint — milestone 28
Added offline installed-runtime --acceptance smoke using generated media for all ten modules (thumbnail optional/manual), isolated temporary workspace and JSON timing/result report. Build gate executes frozen runtime before upload. Three source tests added; native validation pending. Windows first; hardware acceptance and final distribution remain open.

### Windows checkpoint — milestone 29
Owner clarified quality-first, no package size cap, up to ~90% resources where available and mandatory normal PC usability/Netflix. Documented rules, added CPU/memory-aware starting thread budget and scoped Windows background worker priority; existing output quality and single-job behavior unchanged. Milestone 28 native 177 tests and all ten module smoke checks passed. Five new tests await CI. Not a hard resource cap or mid-job adaptive scheduler. Bundled FFmpeg and physical acceptance pending.

### Windows checkpoint — milestone 30
Milestone 29 native run 48981794420 passed 182 tests and frozen checks. Added ongoing 3-second Windows CPU/RAM sampling with hysteresis for subsequent subprocess thread requests; preserves quality and avoids interrupting an active encoder. Five focused tests pending native CI. Thresholds provisional; no live encoder reconfiguration/hard cap, bundled FFmpeg and target PC acceptance pending.

### Windows checkpoint — milestone 31
Milestone 30 native 48987995495 passed 187 tests and frozen checks. Added private local FFmpeg/ffprobe/ffplay bundle path, SHA-256 verified staging, manifest gate and isolated PATH frozen testing. CI does not upload the bundled variant. New tests pending. Corresponding source/licensing and old hardware verification remain required before distribution.

### Windows checkpoint — milestone 32
Milestone 31 hosted 48990578320 passed 192 tests and both frozen variants; bundled runtime not uploaded. Full-file SHA-256 binds visual cache v2 and duplicate plans to content; preflight rechecks whole family, rejects old unverified plans. More sequential I/O accepted for correctness; concurrent edits can still race. Three new tests pending. No final release or Android.

### Decizie proprietar — 2026-12-13: AI exclusiv local
Aprobare condiționată: fișierele nu sunt trimise extern și nimănui nu i se acordă acces la ele. Contract actualizat în specificație, reguli și validare: inferență offline, date derivate locale, zero telemetrie, fără servicii remote, model local verificat, fallback clasic, verificări de izolare înainte de activare. Nu a fost integrat niciun model și nu se declară încă izolarea verificată. Milestone 32 native run 49036936710 confirmed 195 tests successful, both frozen acceptance variants passed, 995/998 manifest files verified. Bundled runtime not distributed; Windows first.

### Windows checkpoint — milestone 33
Added developer-only synthetic ESPCN/FSRCNN benchmark and hash-pinned local graph verification; baseline/candidate metrics, CPU target, no media input or downloads. Five new standard-library tests pending. No model chosen or shipped, no OS isolation validated; production AI remains disabled. See docs/AI_OFFLINE_EVALUATION.md.

### Windows checkpoint — milestone 34
Stage 33 native 200/200 and both frozen variants passed. Actual local synthetic neural CPU experiment (PyTorch already installed, no model downloads) achieved +0.5278 dB PSNR vs bicubic on 8 tiny held-out images, slower inference. No real-media or target-PC validation, no pretrained candidate tested, no weights saved, no isolation proof. Two bound tests pending. Production AI disabled; see docs/AI_OFFLINE_EVALUATION.md.

### Windows checkpoint — milestone 35
Stage 34 hosted 49067673800 passed 202 tests and both frozen variants. Added bounded fixed-corner masked retrieval for Medium/Strict visual duplicate analysis, review-only on masked hints; no new decode or AI. Two regressions pending. Arbitrary overlays and real-corpus accuracy remain unvalidated. Production AI stays disabled.

### Windows checkpoint — milestone 36
Stage 35 native 49078013824 passed 204 tests and both frozen variants. Persistent indexed Sorter previous/next for pending/skipped, no implicit Undo or counter changes; explicit actions and identity guards preserved. Source field edits invalidate old preview/targets. Four new tests pending native CI. Target PC interactive validation, FFmpeg redistribution and production AI privacy gates remain open.

### Windows checkpoint — milestone 37
Stage 36 native 49121128590 passed 208/208 and both frozen variants. Video Cut single-index ownership, cooperative preview retirement, stale-generation guard and cleanup on source/module/app change. Active export retains lease until completion. Five lifecycle tests pending. Continuous cut playback, distribution licensing and hardware acceptance remain open. No Android/AI activation.

### Windows checkpoint — milestone 38
Stage 37 native 49131503821 passed 213/213 and both frozen variants. Video Cut silent continuous preview, bounded frame queue, pause/EOF exact re-decode using indexed PTS; approximate live clock, no mark/export until confirmed frame. Correct indexed video stream selection. Four new tests pending native CI. No audio preview in Cut yet, no physical acceptance, release or AI activation.

### Windows checkpoint — milestone 39
Stage 38 hosted 49134228424 passed 217/217, both frozen variants. Video Cut adds independent FFplay A/V audition of selected frame or interval, selectable audio track, exact frame preserved/redecoded, approximate external seek only. Four regression tests pending. Physical audible playback not verified; no public full bundle, AI activation or Android.

### Windows checkpoint — milestone 40
Stage 39 hosted 49184346891 passed 221/221 and both frozen variants. Added 224-file generated real-video collection benchmark with cold/warm duplicate analysis, labeled ground truth, accuracy, throughput, subprocess/cache metrics and unchanged source verification. Separate Windows CI benchmark and four regression tests pending. No actual large-corpus result or physical PC measurement yet; no release/APK/AI activation.

### Windows checkpoint — milestone 41
Stage 40 native 225/225 and both frozen variants passed. Generated-video benchmark 49434341619: 123/128 true pairs, zero false positives, five misses; 125.396 s cold / 28.391 s warm, 960/0 decodes, unchanged originals. Optimized exact-equivalent luminance arithmetic; isolated Linux microbenchmark ~3.74x for that calculation only. Added equivalence regression and missed-family diagnostics; native suite and repeated collection benchmark pending. No target-PC performance claim.

### Windows checkpoint — milestone 42
Stage 41 benchmark successful, accuracy unchanged (123/128, zero false positives), slower end-to-end timings 139.550/74.926 s; missed families 112/114/116. Native 225/226, WinError 32 after silent playback; build blocked. Added bounded Windows share-release probe and safe rename retry, reader-owned pipe cleanup. Five tests pending. No claim of fixed root cause or performance gain until native validation. No AI/APK/public release.

### Windows checkpoint — milestone 43
Stage 42 native 49710424674 green: 231/231, both frozen variants. Executed local six-fixture short-clip sampling experiment, 30/30 RGB samples byte-identical, 30→6 decoder processes, 2.476→0.608 s. Recorded reproducible tool, raw result and Windows comparison workflow; two new tests pending. Experimental only, production unchanged; need native equivalence and broader corpus before adoption. No APK/AI/public release.

### Windows checkpoint — milestone 44
Stage 43 native 233/233; six-fixture Windows batch experiment 30/30 exact. Latest 224-file baseline 122/128 matches, zero false positives, six misses, 144.736/54.226 s. Shared unchanged anchor policy and experimental bounded batch adapter, paired same-corpus comparison of every raw RGB frame from distinct byte streams. Five new regressions and full comparison CI pending. Production sampler/cache unchanged; no AI/APK/public release.

### Windows checkpoint — milestone 45
Stage 44 238/238 native; paired collection 960/960 equal, 960→192 calls, 73.179→14.617 s sampling-only. Production bounded short H264 MP4 batch path enabled for conservative metadata subset; independent fallback, same grouping safety, cache version 3 and per-plan sampling counters. Five tests and production benchmark pending. No guarantee of arbitrary media equivalence or target hardware speed. No AI/APK/public release.

### Windows checkpoint — milestone 46
Stage 45 native 243/243, both frozen variants green; benchmark still running at checkpoint. Bounded second lookup after sparse saturation, paired bands only, recovered strong evidence review-only with original saturation retained. Diagnostics for held reasons/missed-family members. Four tests pending. No claim of recovered automatic pairs or speed gain; no AI/APK/public release.

### Windows checkpoint — milestone 47
Stage 46 native 247/247 and frozen variants passed. Stage 45 cold benchmark 73.975 s, 192 decodes, 123/128 pairs and zero false positives; Stage 46 122/128, zero false positives, four review edges, saturation confirmed in held reasons. Candidate budget 512 for <=512 distinct representatives, 128 unchanged in large collections, same strong visual and complete-link gates. Three new regression tests, review-edge ground truth metrics. New CI pending; no unverified recall claim, AI activation, APK or release.

### Windows checkpoint — milestone 48
Read-only in-app duplicate review of saved plans, bounded 50-pair pages, ambiguous/all filter, two hash-verified still previews, source scope and stale row checks. Five backend tests and expanded native screen smoke. No promotion or mutation. Stage 47 workflows were running at start; native validation pending. Windows first, AI disabled, no public release/APK.

### Windows checkpoint — milestone 49
Stage 48 native 255/255; generated collection 128/128 pairs, zero false positives/misses, 105.200/62.617 s, 960/960 paired RGB. Strict package inventory verifier and build gate, additional files/dirs rejected, five new tests pending native CI. Unsigned development package only; licensing, distribution and target PC acceptance remain open. No AI/APK.

### Windows checkpoint — milestone 50
Stage 49 native 260/260 and strict frozen inventory passed. Private FFmpeg build provenance capture, mixed/nonfree runtime rejection, binary/DLL hashes and reported license included in manifest; four regression tests pending CI. Exact corresponding source and dependency review still unresolved; no public redistribution, hardware acceptance, AI activation or APK.

### Windows checkpoint — milestone 51
Stage 50 native 264/264, actual provenance and strict frozen variants passed (995/999). OS-reported CPU features and scalar-dispatch synthetic smoke added, frozen build gate plus provenance-only artifact; three tests pending CI. No old-CPU emulation or compatibility guarantee. Public distribution still gated by source/license evidence; no AI/APK/release.


## Clarificare obligatorie — 2026-12-16: Windows pentru un singur PC

Proprietarul precizează: «Fa aplicatia doar pentru pc-ul meu» și «Nu o voi folosi pe pc-uri mai vechi». Ținta Windows este exclusiv calculatorul proprietarului (configurația raportată anterior: Intel Core i7-870, 24 GB RAM, GeForce GT 420; versiunea exactă de Windows, stocarea și configurația efectivă se confirmă prin diagnostic local). Nu se urmărește suport pentru alte PC-uri, procesoare mai vechi decât acesta, alte arhitecturi sau o matrice generală de compatibilitate. Nu se impune un plafon artificial de resurse ori dimensiune; calitatea, siguranța și utilizarea concomitentă normală rămân obligatorii. Păstrăm diagnosticul scalar ca verificare utilă pentru procesorul țintă, fără a-l transforma în proiect de suport universal; nicio dezactivare globală a optimizărilor CPU în procesarea obișnuită. Acceptarea finală se face pe PC-ul țintă, inclusiv testul de utilizare concomitentă. Pachet portabil pentru uz personal, fără lansare publică solicitată. Obligațiile de licențiere pentru orice copiere/distribuție aplicabilă rămân respectate; nu se publică binare neauditate. Android rămâne etapa ulterioară deja stabilită. Această clarificare înlocuiește orice obiectiv anterior de suport Windows generalizat.

### Windows checkpoint — milestone 52
Personal-PC focus: common tool adapter uses bounded child process wait rather than unconditional sleep; preserves cancellation/checks and deadline. Four new regressions pending CI; no speed claim before measurement. Previous verified native suite 264/264, scalar-dispatch and personal-scope validation still running at start. Target hardware acceptance remains open.

### Windows checkpoint — milestone 53
Stage 52 native 271/271 and both frozen variants green. Local synthetic Full HD target workload, UI/CLI, CPU/RAM samples, time and verified frame count, no personal media/network; four tests pending. Foreground playback must be observed manually on owner's PC; no claim of actual target acceptance. No public release/AI/APK.

### Windows checkpoint — milestone 54
Stage 53 native 275/275, Full HD regression and frozen variants passed. Exact-only grouping now requires streamed full-family SHA-256 preflight, stops remainder after conflict, reports held/partial groups. Three new tests pending. Additional I/O for exact members; post-preflight races remain possible. Target acceptance not yet performed.

### Windows checkpoint — milestone 55
Stage 54 native 278/278. Sorter destination shortcut reassignment implemented with persistent mapping, conflict checks and rename Undo preserving changed keys. Four new tests pending native CI. No target acceptance yet.

### Predare către Codex — 2026-12-17
Milestone 55 validat: CI 49914252811 la 61a10c7, 282/282 teste în 113.698 s; cele patru teste Sorter noi au trecut, ambele variante frozen scalar/acceptance/inventory PASS (995/999). Artefact dev 17051983689 fără FFmpeg; raport proveniență 17054315001. Proprietarul cere continuare autonomă, fără pauze și rapoarte intermediare. Vezi [misiunea](CODEX_MISSION.md) și [handoff tehnic](CODEX_HANDOFF_2026-12-17.md) pentru contract, backlog, limite și criterii. Windows personal PC încă neacceptat fizic, pachet final nelivrat, AI dezactivat, Android neînceput. Nu se reia de la zero.

### Windows checkpoint — milestone 56
Bază main 3d1a461, CI 49932720724 verde. Folderul de modele Untrunc este indexat la nevoie pentru un singur lot. Fără identificarea camerei, compatibilitatea rămâne estimată. Decupajele asimetrice nu autorizează mutări. Zece teste țintite trecute local pentru selecție, anulare, Undo, reluare, fragmente ISO, imagini și comparații. Validarea aplicației pe PC, auditul binarelor și Untrunc real rămân deschise.

### Windows checkpoint — milestone 57
Benchmark local al versiunii 56, Linux, FFmpeg 7.1.5, 224 fișiere video sintetice Rapid. 128/128 perechi identificate, zero false pozitive și negative, 37,983 s inițial și 12,460 s la reluare, originale intacte. Raport în docs/benchmarks/VIDEO_DUPLICATES_M56_LINUX.json. Nu măsoară PC-ul proprietarului. Regresie locală intermediară 287 trecute din 292, cinci omise. Trei teste suplimentare de asamblare trecute. AI dezactivat, Android amânat.

### Windows checkpoint — milestone 58
Commit 98b52dacb343ca7fc6ffe4f1471e948f6e8352d1, CI Windows 49935358979 reușit, inclusiv asamblarea offline prin EXE și scriptul separat. Artefact dev 17062087717 și raport 17062167630. Validare locală aferentă pe Linux 290 trecute, 5 omise, 600/600 cadre sintetice Full HD, autotest 10 trecute plus Shell manual. CI Windows 49934792206 și benchmark 49934792234 pentru afbef93 reușite. Milestone 58 adaugă protecții de identitate la miniaturi, comparație FFplay locală și copiere strictă opțională a subtitrărilor. Rezultatele verificărilor Windows pe runner nu confirmă încă utilizarea pe PC-ul țintă.

Validare milestone 58 pe Linux, Python 3.12.14 și FFmpeg 7.1.5. 298 teste, 293 trecute, 5 exclusiv Windows omise, 69,481 s. Matricea locală a trecut 81/81 combinații ale celor nouă containere cu opțiuni implicite, clip sintetic de două secunde cu audio, decodare integrală și SHA-256 al originalului după Undo. Reproducere cu python tools/benchmark_conversion_matrix.py --report rezultat-nou.json. Date în docs/benchmarks/CONVERSION_MATRIX_M58_LINUX.json. Nu dovedește compatibilitatea tuturor codecurilor, variantelor de subtitrare sau înregistrărilor reale.

### Predare după milestone 58

Ultimul cod al aplicației testat în Windows este cef8547f8ec37399c6597e1b8cfc0605962c76cd. CI 49936227681 verde, 298/298. Pachet privat asamblat și verificat din artefacte identificate în WINDOWS_IMPLEMENTATION.md. Ultimul checkpoint adaugă numai evidență, benchmark și scriptul separat pentru verificarea pe PC. Nu este necesară repetarea benchmarkurilor neschimbate.

Următoarele verificări prioritare sunt rularea Verifica-PC.ps1 din MT58 pe calculatorul proprietarului, testele Explorer cu thumbnail lipsă, sunet FFplay, Netflix în paralel, comparația profilurilor, stocarea între volume și acceptarea pe copii reprezentative. Rămân de validat referințele reale Untrunc și cazurile de deteriorare parțială, acuratețea pe materiale reale și conflictele de fișiere în utilizare. Nu promova automat cazurile de luminozitate, crop sau introducere comună pe baza benchmarkului sintetic. Păstrează AI dezactivat și Android amânat până la acceptarea Windows. Nu există aprobare pentru redistribuirea binarelor.

### Windows checkpoint — milestone 59

Pe baza GitHub 3709fb6, commitul 06f3d3c nu a fost găsit prin fetch, API sau căutarea commiturilor. Funcția a fost reimplementată în 1dadaa198535f2104f559e5a4c9cd83202d8e230 ca `--compare-profiles`, cu fixture Full HD identic și execuție secvențială pentru Economic, Echilibrat și Maxim. Pe PC-ul proprietarului, Python 3.12.10 a trecut 303/303 teste în 596,459 s. Buildul PyInstaller onedir a rulat efectiv pe Windows 10 Pro, cu FFmpeg 9.0.2 Full local și verificare strictă a manifestului.

`Verifica-PC.ps1` a trecut doctor, cele zece verificări obligatorii din acceptance, target-load și comparația tuturor profilurilor, fiecare cu 600/600 cadre. Timpii encode au fost 50,125 s Economic, 17,094 s Echilibrat și 17,422 s Maxim. Ecranul aplicației înghețate s-a deschis și a afișat cele zece module. Acceptance marchează separat Thumbnail Fixer ca manual. În Explorer, fixture-ul MP4 H.264/AAC a rămas icon generic, iar MKV și WMV au afișat cadre. Shell a returnat HRESULT 8004b200 pentru MP4. Nu s-au schimbat registry-ul, codecurile sau setările de sistem.

FFplay a încheiat redarea unui WAV sintetic de două secunde cu exit code 0, dar loopback-ul audio al mediului nu a putut fi capturat. Singurul volum fizic local disponibil este C:, iar D: este unitate DVD, deci copierea între volume nu a fost testată. Nu au fost folosite Netflix, materiale personale sau Untrunc real. [CI Windows 49984913724](https://github.com/bogzeanuionutcosmin-ship-it/Media-Toolkit---WindowsApp.exe-AndroidApp.Apk-/actions/runs/49984913724) s-a încheiat cu succes, inclusiv testele, compilarea, verificarea EXE-ului și asamblarea privată fără PATH extern. Singurul artefact nou este raportul JSON `FFmpeg-private-runtime-provenance`, ID 17084497324, 2311 octeți, cu expirare la 2026-12-31 05:40 UTC. Workflow-ul nu a încărcat EXE-uri. Pachetul complet rămâne local și privat. Auditul surselor corespunzătoare pentru FFmpeg și verificarea licențelor tuturor componentelor nu sunt complete, deci nu se declară lansare sau finalizare Windows. AI rămâne oprit, Android amânat.

### Predare după milestone 59

Sursa este pe `main` la commitul 1dadaa1 și a fost împinsă fără executabile. Pachetul privat buildat pe PC și rapoartele sunt în `outputs/MediaToolkit-Windows-private-2026-12-17`, în afara repository-ului. CI Windows 49984913724 este verde, iar artefactul singur este JSON-ul de proveniență menționat mai sus. Următoarele blocaje de acceptare sunt redarea audibilă verificată, testul paralel local cu Netflix, copierea cross-volume când există un volum fizic disponibil, Thumb Fixer pentru MP4 pe această instalare Windows, probe de fișiere reprezentative autorizate și Untrunc real. Windows nu este finalizat. Nu începe Android.

### Actualizare după validarea pachetului final, 2026-12-17

Commitul `2145dcaf23b9266ffdc9de9de7cb601b58d2ba21` include notificările Python, Tcl/Tk și PyInstaller în buildul Windows și le verifică hash-urile. Pachetul local rezultat are 1004 fișiere cu manifestul, 1003 intrări stricte și 715082055 octeți. SHA-256 EXE este `BD32B53DB954D427E0A31584D374C9A692E5B2896D8F61A1B9FF32FBBB680E19`. Cele două copii intermediare au fost supersedate. Prima nu avea notificările Python și PyInstaller. A doua le includea, dar manifestul ei indica commitul anterior codului de asamblare.

Buildul final și `Verifica-PC.ps1` au trecut strict inventory, doctor, 10/10 verificări obligatorii acceptance, target-load și cele trei profiluri la 600 de cadre fiecare. Profilurile au măsurat encode/verify în secunde astfel: Economic 48,578/5,172, Echilibrat 15,437/1,672, Maxim 15,125/1,563. CPU este sarcina agregată a sistemului, nu consumul exclusiv al aplicației.

Suita locală de 303 teste a trecut în 596,459 s pe sursa aplicației. [GitHub Actions 49987470143](https://github.com/bogzeanuionutcosmin-ship-it/Media-Toolkit---WindowsApp.exe-AndroidApp.Apk-/actions/runs/49987470143) a trecut pe commitul de asamblare. Checkpointul documentar b3d804e a trecut de asemenea în run 49991029343. Singurul artefact al acestuia este JSON-ul de proveniență 17086293373, 2311 octeți, cu expirare la 2026-12-31 06:22 UTC. Nu se încarcă executabile.

Notificările și raportul FFmpeg sunt incluse, dar proveniența încă declară că sursa exactă corespunzătoare și auditul licențelor terțe nu sunt complete și redistribuirea nu este aprobată. Explorer nu a afișat thumbnail pentru MP4 H.264/AAC și a returnat HRESULT 8004b200. WAV-ul sintetic a rulat prin FFplay cu exit code 0, fără confirmare auditivă. Există numai volumul fizic C:, D: este DVD. Nu s-au accesat media personale, Netflix sau Untrunc real. Windows nu este finalizat, AI rămâne dezactivat, Android este amânat.

Benchmarkul Windows generat local cu 128 familii Rapid a creat 224 fișiere video sintetice de 4 s la 96×72. Generarea a durat 143,386 s. Scanarea rece a durat 601,458 s și reluarea cu cache 225,207 s. Au fost găsite 128/128 perechi corecte, fără rezultate fals pozitive ori negative, fără erori de scanare și fără modificarea fișierelor sursă. Scanarea rece a folosit 192 decodări vizuale, iar reluarea a avut 192 hit-uri din cache. După mai multe minute de utilizare CPU, prioritatea procesului a fost coborâtă la BelowNormal pentru a păstra PC-ul utilizabil. Timpii nu reprezintă un baseline la prioritate implicită și fixture-ul mic nu reprezintă filmări naturale. Repetă benchmarkul la prioritate implicită înainte de a concluziona asupra unui regres sau câștig de performanță.

### Windows checkpoint — milestone 60

Pachet local nou cu interfață închisă predominant albastră/neagră și Untrunc CLI x64 inclus. Untrunc este fixat la commitul upstream `80844ce6412488331c51c1a831cb6ca0ee073dde`; pachetul păstrează cele șapte DLL-uri, `COPYING`, sursa arhivată și proveniența hash-pinned. Repararea are nevoie de un clip intact compatibil. Testul real pe clipuri sintetice a trecut 2/2 și nu a modificat nici intrarea deteriorată, nici referința.

Pe PC-ul fizic i7-870/24 GiB/GT 420/Windows 10 Pro 19045, suita Python 3.12.10 a trecut 312/312 teste în 524,918 s fără omisiuni. Buildul PyInstaller 6.12.0 a produs pachetul onedir privat de 746.881.662 octeți și 1.014 fișiere în manifestul strict. SHA-256 EXE este `EF8F989C26E08F30558F634F857A1BD12821F22F408D5BEAA4DE4209FD47EA22`. Doctor, target-load și compare-profiles au trecut. Acceptarea are 10/10 verificări obligatorii trecute, cu Thumbnail Fixer separat ca manual din cauza HRESULT `0x8004b200` la MP4 sintetic. Comparația a verificat 600/600 cadre pentru fiecare profil.

Commitul aplicației și UI-ului este `cc47c99`; corecțiile buildului sunt `8bd4b91`, `42ac52f` și `01a6681`. Toate sunt pe `main`. Runul CI `50073934374` a eșuat când PowerShell 7 a evaluat lista goală a parametrilor opționali Untrunc. Codul a fost corectat, iar [CI `50075016342`](https://github.com/bogzeanuionutcosmin-ship-it/Media-Toolkit---WindowsApp.exe-AndroidApp.Apk-/actions/runs/50075016342) a trecut. Singurul artefact este JSON-ul `FFmpeg-private-runtime-provenance`, ID `17128030049`, 2311 octeți, cu expirare la 2026-12-31 14:26:51 UTC. Niciun executabil nu a fost publicat.

Pachetul privat și rapoartele sunt în `outputs/MediaToolkit-Windows-private-2026-12-17-blue-untrunc/`. Rămân de închis Thumbnail Fixer pentru MP4, confirmarea audio, folosirea simultană cu Netflix, copierea între volume fizice și verificarea pe media reprezentativă autorizată. FFmpeg încă nu are audit complet al sursei exacte și licențelor terțe, iar redistribuirea este neaprobată. Windows rămâne deschis, Android nu începe.

## MT62 — Miniaturi Windows

După MT61 (fc8f989), un MP4 sintetic H.264 pe PC a returnat 8004b200. Aceleași fluxuri în MKV au primit miniatură. Thumbnail Fixer încearcă opțional MKV prin copierea tuturor fluxurilor, înaintea remuxului MP4 la această eroare. Originalul rămâne pe loc la succes MKV. Verificarea Shell precedă decodarea completă a rezultatului, care rămâne obligatorie înainte de publicare. 14 teste de reparare și miniaturi trecute. Proba locală a confirmat test_Fixed.mkv cu MP4 intact. Nu se modifică asocierile Windows. Nu există încă benchmark pe loturi mari. Android amânat.
