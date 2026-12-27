# MediaToolkit Windows 68 — plan înaintea implementării

## Punct de plecare

Versiunea privată 67 include modificări locale ulterioare documentației 62. În 63 a dispărut conversia în MKV pentru miniaturi. Versiunea 64 a adăugat asocierea MP4 și barele separate. În 65 s-a eliminat rescrierea clipurilor din Thumbnail Fixer. În 66 au apărut dialogurile de finalizare, iar 67 adaugă furnizorul opțional F4V, MXF, RM și RMVB. Versiunea 68 păstrează verificarea în regim de citire. Android rămâne în așteptare.

## Modificări propuse și verificări

1. **Inventar foto și video.** În `catalog.entries` filtrez extensiile înainte de citirea metadatelor și verific joncțiunile numai înainte de coborârea în directoare. Păstrez excluderile, tratarea erorilor, verificarea anulării pentru fiecare intrare și limitele de memorie. Compar pe același arbore sintetic mixt rezultatele, durata mediană și apelurile de sistem înainte și după.
2. **Miniaturi pentru loturi mari.** În `thumbnail` și `entrypoint` înlocuiesc lansarea unui proces pentru fiecare cerere Shell cu un proces izolat reutilizat în loturi limitate. Procesul primește pe canal local calea unui singur fișier la un moment dat. Păstrez limita de timp pe cerere, repornirea după eroare și închiderea la anulare. Verific aceeași colecție sintetică cu ambele variante, numărul de porniri, durata, răspunsurile Windows și integritatea originalelor.
3. **Diagnostic și progres.** Pentru MP4/M4V fără miniatură adaug în CSV indicii structurale limitate, inclusiv antet la 16 KiB, bloc trunchiat sau lipsa indexului. Nu declar automat corupție, nu mut clipuri și nu citesc integral fișierele mari. Verific raportarea a 4/4 extensii la butonul dedicat și 22/22 la verificarea completă, inclusiv în timpul testelor pe format.
4. **Livrare privată pe Windows.** Integrez furnizorul nativ în pachetul local și pasul de actualizare a scurtăturii MediaToolkit.lnk la promovarea versiunilor validate. Verific manifestul, pornirea interfeței, diagnosticul și acceptanța înainte de schimbarea țintei. Setez directorul de lucru lângă executabil. Protejez scurtăturile străine, fișierele adăugate de utilizator și furnizorii Explorer în uz. Elimin doar pachetele vechi identificate, păstrând istoricul Git și rapoartele.

## Criterii de acceptare

Rulez testele unitare și de integrare relevante, suita Windows disponibilă și verificările pe executabil. Consemnez separat rezultatele măsurate, erorile și verificările manuale rămase. Nu public executabile, date personale, căi private sau fișiere media. Nicio schimbare a pragurilor de detecție a duplicatelor.

## Ajustări după primele măsurători

Pe discul de test am observat întârzieri la scrierea catalogului SQLite temporar. Testez dezactivarea sincronizării forțate exclusiv pentru acest catalog recreat la fiecare rulare și șters la ieșire. Păstrez sincronizarea planurilor persistente, istoricul Undo și validarea SHA-256 înaintea mutării. La revizuirea fragmentelor video, aplic decalajul estimat și în previzualizarea alăturată.

## Rezultate pe Windows 10 x64

Codul pachetului privat este `a751a1a`. Planurile publicate înaintea modificărilor sunt `3b88474` și `435bf56`. Detaliile despre identificarea duplicatelor se află în [DUPLICATES_68.md](DUPLICATES_68.md).

| Test sintetic | Înainte | După |
|---|---:|---:|
| Enumerare a 2.000 de intrări, mediană din 10 repetări | 273,305 ms | 45,761 ms |
| Apeluri Python pentru verificarea joncțiunilor | 2.011 | 10 |
| Apeluri DirEntry.stat | 2.000 | 1.000 |
| 32 de cereri Shell, rularea 1 | 20,547 s | 1,719 s |
| 32 de cereri Shell, rularea 2 | 17,922 s | 0,937 s |
| Procese pentru cele 32 de cereri | 32 | 1 |

Inventarul a întors aceleași 1.000 de intrări media în aceeași ordine. Timpul măsurat este doar pentru enumerare. Miniaturile au folosit aceleași căi absolute, 24 de copii ale unui MP4 sintetic și 8 probe nevalide. Rezultatele pe fiecare cale, hashurile și datele de modificare au rămas identice. Rulările pot beneficia de cache-ul Windows. Procesul din executabilul livrat a confirmat și el 24 de rezultate și 8 refuzuri. O sesiune este limitată la 32 de cereri, inclusiv reîncercările.

CSV-ul adaugă indicii pentru MP4/M4V fără miniatură prin citirea a cel mult 1.032 de octeți de antet. Detectarea structurii nu autorizează o mutare. Butonul dedicat afișează 4/4 la final, iar verificarea completă afișează 22/22.

Validarea locală a cuprins rulări parțial suprapuse de 76, 47 și 55 de teste trecute. O rulare anterioară în paralel a lăsat două fotografii în așteptare în loc să le grupeze. Testul a trecut din nou în rulările de 76 și 55. Cauza exactă a acestui eșec nu a fost stabilită. Testele Tk colectează explicit obiectele după fiecare fereastră pentru a evita eliberarea variabilelor pe firul unui worker. Nu s-a rulat integral întreaga suită a proiectului.

Pachetul a trecut verificarea strictă a 976 de fișiere, diagnosticul, acceptanța și verificarea ferestrei principale. Pentru livrările viitoare pe PC-ul proprietarului, folosiți `tools/build-windows-dev.ps1 -OwnerRelease` cu un director nou, Python 3.12, instrumentele native x64 și dependențele FFmpeg și Untrunc verificate. Pentru un pachet deja asamblat, rulați `tools/promote-windows.ps1 -Bundle <folderul cu MediaToolkit.exe>`. Acest pas repetă verificările și actualizează scurtătura de pe Desktop. Înainte de curățare verificați referințele către furnizorul Explorer, aplicațiile deschise și manifestele. Păstrați fișierele necunoscute. Nu încărcați binare pe GitHub.

Ultima rulare de control a trecut 38/38, inclusiv testul anterior instabil al copiilor exacte. Scurtătura a fost recitită după înlocuire și deschide versiunea 68. Au fost retrase 13 directoare cu pachete vechi, aproximativ 9,6 GB de fișiere. Rapoartele și istoricul surselor au rămas disponibile.
