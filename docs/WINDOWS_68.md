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
