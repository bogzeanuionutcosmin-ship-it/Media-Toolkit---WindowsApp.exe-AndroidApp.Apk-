# MISIUNE CODEX — MEDIA TOOLKIT: CONTINUARE AUTONOMĂ PÂNĂ LA FINALIZARE
Repository: `bogzeanuionutcosmin-ship-it/Media-Toolkit---WindowsApp.exe-AndroidApp.Apk-`
Branch: `main`
Checkpoint de cod verificat: `61a10c7aa6da271d0f4b7d0f5310256276144141`
Data: 2026-12-17

Preia proiectul Media Toolkit în stadiul actual. Citește integral, în această ordine:
1. docs/CODEX_HANDOFF_2026-12-17.md
2. docs/MEDIA_TOOLKIT_SPEC.md
3. docs/DEVELOPMENT_RULES.md
4. docs/VALIDATION_PLAN.md
5. docs/WINDOWS_IMPLEMENTATION.md
6. docs/DECISIONS_AND_PROGRESS.md
7. docs/WINDOWS_PORTABLE.md
8. docs/AI_OFFLINE_EVALUATION.md

Verifică HEAD real și starea CI. Ultimul checkpoint verificat are 282/282 teste trecute (run 49914252811); benchmarkul anterior are 128/128 perechi cunoscute, 0 false pozitive pe corpus sintetic. Nu repeta ce este deja implementat și validat decât pentru regresii sau modificări care afectează rezultatele.

## Regim de lucru
Lucrează autonom și continuu pe main, fără pauze voluntare, confirmări de rutină, întrebări inutile sau rapoarte intermediare în conversație. Analizează, implementează, testează, repară și treci imediat la următoarea sarcină. Commit-uri și documentație actualizate în Git, fără force push și fără a suprascrie munca altcuiva. Dacă un punct depinde de hardware/acces extern, documentează-l și continuă independent. Nu ocoli limitele sandbox/permisiuni și nu inventa rezultate. Dacă execuția se termină dintr-o limită reală, salvează checkpoint complet; nu pretinde lucru ulterior în fundal.

## Obiectiv obligatoriu
Finalizează întâi Windows cu toate cele zece module, pachet portabil complet pentru uz personal, FFmpeg/ffprobe/ffplay și dependențe verificate, apoi Android numai după acceptarea Windows. Windows este EXCLUSIV pentru PC-ul meu: i7-870, 24 GB RAM, GT 420 (confirmă configurația reală prin diagnostic). Nu optimiza pentru alte PC-uri mai vechi și nu pregăti distribuție publică. Dimensiunea pachetului nu mă interesează, chiar 5 GB este acceptabil; folosește până la aproximativ 90% din resursele disponibile dacă pot folosi PC-ul normal și viziona Netflix concomitent. Poate dura și 10 ore. Calitatea, precizia, siguranța datelor și eficiența au prioritate. Un singur job intensiv, UI receptivă, profiluri Economic/Echilibrat/Maxim, fără degradare automată a calității.

## Priorități de implementare
Execută backlog-ul ordonat din handoff: funcțiile restante, robustețea mutărilor și Undo, Corupte comun, detectare duplicate greu de identificat și colecții mari, performanță pe clipuri lungi/rezoluție mare, Sorter, conversii, cut/intro, extractor, repair/thumbnail, enhance; apoi benchmark și pachet complet. Nu relaxa pragurile ca să obții un benchmark mai bun. Nu suprascrie sau pierde fișiere, nu șterge definitiv, nu confunda eroare de acces/codec cu corupție. Verifică rezultatele înainte de mutarea originalelor.
AI doar offline/local, fără date trimise extern, fără acces remote, fără telemetrie și fără descărcări automate. Modele/runtime cu proveniență/licență/hash și izolare verificată, compatibilitate CPU; dacă nu se poate verifica, AI rămâne dezactivat și modulele clasice funcționează. Nu modifica firewall fără autorizare. Nu folosi servicii plătite.
Pregătește build-ul complet local, verifică licențele/notificările și sursele corespunzătoare pentru dependențele distribuite; nu publica binare neauditate. Nu declara produsul finalizat doar pentru că CI este verde. Verifică fizic PC-ul dacă ai acces autorizat; altfel pregătește testele locale și lasă numai acceptarea fizică explicit neconfirmată, fără a bloca restul.

## Raportare
Nu vreau rapoarte intermediare, doar documentație internă actualizată. Un singur raport la finalul execuției, când ai terminat obiectivele accesibile sau există o limită inevitabilă: ce ai implementat, ce teste ai executat cu rezultate reale, HEAD, link/cale exactă a pachetului, ce nu a fost verificat și intervenția mea strict necesară. Nu te opri după fiecare modificare; începe imediat cu HEAD-ul actual.
