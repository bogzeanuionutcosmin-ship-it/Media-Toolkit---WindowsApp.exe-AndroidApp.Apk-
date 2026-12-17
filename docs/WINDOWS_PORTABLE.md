# Media Toolkit — pachet Windows de dezvoltare, nu release

**Windows înainte de Android.** Pachetul curent este pentru testare, nu versiunea finală. Validarea GitHub Actions pe Windows nu înlocuiește verificarea i7-870 / 24 GB / GT 420 și a versiunii Windows efectiv instalate. Un pachet privat cu runtime media a fost construit local pe Windows la 17 decembrie 2026. Proveniența lui păstrează aprobarea de redistribuire dezactivată.

Interfața curentă folosește o temă închisă, predominant bleumarin/negru cu accente albastre, pe meniul principal și ecranele modulelor. Pachetul este PyInstaller `onedir`, astfel că MediaToolkit.exe pornește aplicația din folderul său de lângă DLL-uri și fișierele runtime.

Workflowul GitHub validează buildul, dar nu încarcă executabile noi. Pentru o versiune actuală, construiește pachetul local din sursă, conform secțiunii de mai jos. Artefactele vechi din Actions pot expira și pot conține o versiune anterioară.

## Configurare pentru utilizare locală, offline

1. Dacă folosești un artefact istoric `MediaToolkit-Windows-dev`, extrage întregul folder, nu doar `MediaToolkit.exe`. Biblioteca Python/Tk și celelalte fișiere ale aplicației sunt în pachetul onedir. Pentru buildul actual folosește pașii de compilare locală.
2. Fără parametrul `-FFmpegBin`, FFmpeg și ffprobe compatibile trebuie să existe deja pe PC. Pentru un pachet privat local, poți indica un folder cu `ffmpeg.exe`, `ffprobe.exe` și opțional `ffplay.exe`. Constructorul copiază runtime-ul, verifică hash-urile și înregistrează configurația. Aplicația nu descarcă automat binare și nu necesită servicii online pentru operațiile media.
3. Pornește `MediaToolkit.exe`, alege **Economic** și apoi **Diagnostic PC / FFmpeg**. Raportul JSON rămâne local în directorul de stare MediaToolkit; verifică mesajul din bara de progres. Testează întâi pe o copie a sursei, nu pe arhiva unică.

### Diagnostic fără GUI

În PowerShell, din folderul pachetului, folosește un nume de raport nou:

```powershell
$report = Join-Path $PWD ('diagnostic-' + [Guid]::NewGuid().ToString('N') + '.json')
$p = Start-Process -FilePath (Join-Path $PWD 'MediaToolkit.exe') -ArgumentList @('--doctor', ('"' + $report + '"'), 'Economic') -Wait -PassThru
Get-Content -LiteralPath $report -Raw
$p.ExitCode
```

Cod 0: trecere test sintetic CPU H.264/AAC (640×360, 50 cadre, 2 secunde). Cod 2: test blocat/eșuat sau imposibilitate de a scrie raportul. Nu se citesc videoclipuri, fotografii ori foldere personale și nu se transmite raportul. Raportul include platforma, informații sistem, căile/versiunile instrumentelor, capabilități declarate și timpi ai fixture-ului. Nu este dovadă de compatibilitate cu orice codec, GPU sau de performanță pe colecții reale. FFplay absent nu blochează testul de bază.

Opțional, verifică integritatea pachetului după extragere comparând SHA-256 ale fișierelor cu `manifest.sha256.json`. Manifestul este inventar de integritate al artefactului, nu semnătură digitală autenticată.

## Compilare privată din sursă

Constructorul local necesită Python 3.12, Git, PyInstaller 6.12.0, FFmpeg și ffprobe funcționale:

```powershell
python -m pip install pyinstaller==6.12.0
powershell -NoProfile -File tools/build-windows-dev.ps1
```

Scriptul rulează testele sursei, compilează onedir, verifică executabilul real prin diagnostic sintetic și generează manifestul. CI poate evita repetarea suitei deja trecute folosind `-SkipSourceTests`. Nu publică și nu instalează nimic pe PC în mod automat.

Constructorul include în `licenses/` notificările Python, Tcl/Tk și PyInstaller găsite în instalarea locală și verifică hash-ul copierii. Când este furnizat `-FFmpegBin`, raportul `tools/runtime-provenance.json` consemnează binarele, hash-urile, configurația și textul de licență raportat de build. Aceste fișiere de notificare și proveniență nu înlocuiesc identificarea exactă a sursei corespunzătoare sau auditul licențelor tuturor bibliotecilor. Pachetul privat din 17 decembrie 2026 rămâne neaprobat pentru redistribuire. Workflow-ul GitHub verifică buildul fără să încarce executabile.

Untrunc este opțional la build. Cu `-UntruncBin`, `-UntruncSource` și `-UntruncLicense`, constructorul acceptă numai CLI-ul x64 și cele șapte DLL-uri ale buildului Windows fixat la commitul upstream `80844ce6412488331c51c1a831cb6ca0ee073dde`, verifică SHA-256, copiază GPL-ul și arhiva sursă corespunzătoare și scrie `tools/untrunc-provenance.json`. Exemplu pentru fișiere deja descărcate și verificate:

```powershell
powershell -NoProfile -File tools/build-windows-dev.ps1 `
  -FFmpegBin 'C:\FFmpeg\bin' `
  -UntruncBin 'C:\Untrunc\untrunc_x64' `
  -UntruncSource 'C:\Untrunc\untrunc-80844ce6412488331c51c1a831cb6ca0ee073dde-source.zip' `
  -UntruncLicense 'C:\Untrunc\COPYING'
```

Executabilul aplicației îl găsește la `tools\untrunc.exe`. Nu este introdus în fișierul MediaToolkit.exe ca binar unic; lângă el rămân DLL-urile proprii Untrunc și dependențele onedir ale aplicației. CLI-ul este apelat numai când Video Repair încearcă o reparare pe baza unui clip de referință. Buildul upstream folosește propriul set de DLL-uri FFmpeg 3.3.4, separat de FFmpeg-ul pachetului. Testul `test_untrunc_integration.py` generează un MP4 sintetic trunchiat, verifică recuperarea reală și se asigură că referința și intrarea deteriorată rămân neschimbate. Nici sursele și nici executabilele private Untrunc nu sunt încărcate de workflow-ul GitHub.

## Dependențe și distribuție

Pachetul de dezvoltare fără `-FFmpegBin` **nu include FFmpeg/ffprobe/ffplay**. Fără setul complet de trei parametri `-UntruncBin`, `-UntruncSource` și `-UntruncLicense`, nici Untrunc nu este inclus. Pentru orice distribuire, chiar dacă este doar o copie personală, păstrează codul sursă fixat și notificările corespunzătoare. Auditul licențelor și dependențelor rămâne separat de verificarea hash-urilor. Verifică și licențele Python/Tk/PyInstaller și codec/patente pentru distribuția vizată.

Documentație primară:
- FFmpeg: https://ffmpeg.org/legal.html și https://ffmpeg.org/doxygen/trunk/md_LICENSE.html
- Python 3.12 pe Windows: https://docs.python.org/3.12/using/windows.html
- PyInstaller onedir: https://pyinstaller.org/en/latest/operating-mode.html

Nu se promite suport pentru o versiune Windows sau CPU neconfirmată doar pe baza documentației Python. Nu se lansează un EXE final sau un APK înainte de acceptarea aplicabilă.

## Verificare automată a integrității

Dintr-o copie de încredere a codului sursă, cu Python 3.12: `python -m media_toolkit --verify-package "C:\cale\MediaToolkit"`. Cod 0 înseamnă că dimensiunile și SHA-256 ale tuturor fișierelor enumerate corespund manifestului; cod 2 indică o problemă. Constructorul execută verificarea automat înainte de încărcarea artefactului. Comanda nu execută fișierele verificate și nu modifică pachetul. Manifestul este nesemnat, deci nu dovedește autenticitatea și nu verifică fișiere suplimentare, inclusiv FFmpeg instalat separat. Folosește o copie de încredere a verifierului, nu un EXE suspect.

## Autotest media local, fără fișiere personale

Din PowerShell, după configurarea FFmpeg, rulează:

```powershell
$report = Join-Path $PWD ('autotest-' + [Guid]::NewGuid().ToString('N') + '.json')
$p = Start-Process -FilePath (Join-Path $PWD 'MediaToolkit.exe') -ArgumentList @('--acceptance', ('"' + $report + '"'), 'Economic') -Wait -PassThru
Get-Content -LiteralPath $report -Raw
$p.ExitCode
```

Autotestul creează un clip și o imagine sintetice într-un director temporar, exercită cele zece module (miniatura poate necesita verificare manuală) și salvează rezultatele/timpii în JSON. Nu scanează colecția personală și nu transmite date. Codul 0 indică trecerea verificărilor de bază obligatorii; codul 2 indică o problemă. Nu este test de performanță pe volume mari, validare a tuturor funcțiilor, test de interfață sau acceptare finală. Constructorul Windows execută și această verificare pentru pachetul de dezvoltare înainte de upload.

## Pachet portabil privat, cu FFmpeg inclus (opțional)

Constructorul acceptă un folder bin de încredere, pregătit local, cu ffmpeg.exe, ffprobe.exe, ffplay.exe din același build și DLL-urile din același director dacă este necesar. Folosește un build autonom sau cu DLL-uri locale. Nu se descarcă nimic automat.

```powershell
powershell -NoProfile -File tools/build-windows-dev.ps1 -FFmpegBin 'C:\FFmpeg\bin'
```

Rezultatul privat se găsește în dist/MediaToolkit. Testele EXE rulează cu PATH redus la directoarele Windows și verifică explicit că toate cele trei instrumente provin din folderul tools. Manifestul consemnează includerea runtime-ului și hash-urile. CI păstrează artefactul obișnuit fără FFmpeg, apoi verifică separat un build privat cu runtime-ul instalat pentru teste; nu încarcă acel pachet cu binarele FFmpeg. Pachetul privat nu este un release autorizat pentru redistribuire. Notificările/licențele, sursa corespunzătoare pentru FFmpeg și bibliotecile incluse, compatibilitatea CPU/Windows și condițiile de distribuție trebuie verificate înainte de publicare. Vezi https://ffmpeg.org/legal.html și https://ffmpeg.org/doxygen/trunk/md_LICENSE.html.

### Verificare strictă înainte de distribuție

Constructorul folosește acum `python -m media_toolkit --verify-package-strict <folder>` pentru pachetul curat: verifică atât hash-urile și dimensiunile, cât și inventarul exact de fișiere și directoarele declarate implicit. Manifestul însuși este singura excepție de fișier. Refuză DLL-uri/executabile suplimentare, directoare neprevăzute și căi redirecționate. Modul obișnuit `--verify-package` rămâne potrivit pentru un pachet de dezvoltare în care utilizatorul adaugă manual instrumente. Verificarea strictă nu înlocuiește semnarea/autenticitatea, analiza licențelor sau validarea compatibilității; nu protejează împotriva modificărilor ulterioare.

### Proveniența runtime-ului privat

Constructorul inspectează cele trei executabile efectiv copiate, salvează în `tools/runtime-provenance.json` hash-urile și dimensiunile binarelor și DLL-urilor, versiunile bibliotecilor, opțiunile de compilare și textul raportat de comanda `-L`. Refuză configurațiile `--enable-nonfree`, diferențele de versiune/configurație/biblioteci între executabile și modificările detectate în timpul inspecției. Raportul intră în manifestul strict. Dacă folderul părinte al lui `bin` conține `LICENSE` sau `README.txt`, constructorul le copiază ca `FFmpeg-LICENSE.txt` și `FFmpeg-BUILD-README.txt`, verificând hash-ul copiei. Aceste fișiere păstrează notificări disponibile și nu demonstrează completitudinea sursei corespunzătoare. Distribuția rămâne neaprobată până la verificarea sursei exacte, a licențelor tuturor dependențelor și a condițiilor aplicabile. Constructorul nu include automat surse și nu descarcă nimic. CI utilizează în prezent build-ul Gyan Essentials 9.1 raportat în jurnalul 49749129780, cu `--enable-gpl --enable-version3 --enable-static`; nu îl publică. Referințe: https://ffmpeg.org/legal.html și https://www.gyan.dev/ffmpeg/builds/ (consultate 2026-12-16).

### Verificare fallback CPU pentru sisteme mai vechi

Diagnosticul raportează instrucțiunile CPU recunoscute de Windows prin `IsProcessorFeaturePresent` și execută un test suplimentar H.264/AAC sintetic de o secundă, 128×96, 20 cadre, cu `-cpuflags 0` la codare și decodare și solicitarea `-x264-params asm=0`. Un rezultat pozitiv verifică această cale de execuție pe sistemul curent, nu emulează un i7-870 și nu dovedește compatibilitatea tuturor bibliotecilor cu procesoare fără AVX. Codul compilat și alte biblioteci pot avea cerințe proprii. Indicatorii Windows pot fi necunoscuți pe versiuni vechi; lipsa raportării nu este o dovadă de lipsă a instrucțiunii. Constructorul cere trecerea testului suplimentar pentru ambele variante EXE, dar semantica `ready` a diagnosticului de bază rămâne neschimbată. Referință: https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-isprocessorfeaturepresent

CI păstrează separat doar raportul de proveniență al runtime-ului privat, fără executabile/DLL-uri FFmpeg. Conform documentației https://ffmpeg.org/legal.html și https://ffmpeg.org/doxygen/trunk/md_LICENSE.html, configurația GPL a build-ului impune verificarea termenilor aplicabili și a sursei corespunzătoare exacte; pagina https://www.gyan.dev/ffmpeg/builds/ identifică furnizorul, dar nu constituie singură dovada completitudinii surselor corespunzătoare. Consultate 2026-12-16. Distribuția publică rămâne neaprobată.


## Clarificare obligatorie — 2026-12-16: Windows pentru un singur PC

Proprietarul precizează: «Fa aplicatia doar pentru pc-ul meu» și «Nu o voi folosi pe pc-uri mai vechi». Ținta Windows este exclusiv calculatorul proprietarului (configurația raportată anterior: Intel Core i7-870, 24 GB RAM, GeForce GT 420; versiunea exactă de Windows, stocarea și configurația efectivă se confirmă prin diagnostic local). Nu se urmărește suport pentru alte PC-uri, procesoare mai vechi decât acesta, alte arhitecturi sau o matrice generală de compatibilitate. Nu se impune un plafon artificial de resurse ori dimensiune; calitatea, siguranța și utilizarea concomitentă normală rămân obligatorii. Păstrăm diagnosticul scalar ca verificare utilă pentru procesorul țintă, fără a-l transforma în proiect de suport universal; nicio dezactivare globală a optimizărilor CPU în procesarea obișnuită. Acceptarea finală se face pe PC-ul țintă, inclusiv testul de utilizare concomitentă. Pachet portabil pentru uz personal, fără lansare publică solicitată. Obligațiile de licențiere pentru orice copiere/distribuție aplicabilă rămân respectate; nu se publică binare neauditate. Android rămâne etapa ulterioară deja stabilită. Această clarificare înlocuiește orice obiectiv anterior de suport Windows generalizat.

### Test local de sarcină pentru PC-ul proprietarului

Din meniu, selectează profilul dorit și `Test sarcină Full HD`. Generează temporar un clip sintetic de 20 secunde, 1920×1080/30 FPS, H.264 CRF20 preset medium și AAC, apoi verifică decodarea celor 600 de cadre. Raportează timpul, viteza relativă la durata clipului, numărul de fire solicitate, încărcarea CPU totală eșantionată și minimul RAM disponibil în timpul codării. Poți utiliza în paralel browserul/Netflix pentru observația manuală a fluidității. Testul nu deschide și nu inspectează browserul, nu citește colecții personale, nu măsoară redarea Netflix și nu demonstrează performanța tuturor modulelor. Datele rămân local în `target-load.json` (nume unic), clipul temporar este eliminat. Testul poate fi anulat din aplicație. Alternativ, `MediaToolkit.exe --target-load <raport-json-nou> Echilibrat`. Raportul indică explicit dacă a trecut fixture-ul; acceptarea pe PC-ul țintă necesită observații reale.

## Asamblare privată din artefacte Windows istorice, fără Python instalat

Procedura se aplică numai unui artefact anterior care încă este disponibil. Workflowul curent nu mai încarcă executabile noi. Pentru codul curent, construiește din sursă cu Python 3.12.

Începând cu milestone 57, extrage separat artefactele de încredere `MediaToolkit-Windows-dev` și `FFmpeg-private-runtime-provenance` din aceeași rulare Windows reușită. Păstrează arhiva de dezvoltare nemodificată. Pregătește local folderul bin al distribuției FFmpeg verificate care corespunde raportului, cu licențele și sursa corespunzătoare păstrate separat. Nu folosi un raport primit de la un terț. Compararea cu un manifest nesemnat nu autentifică editorul. Verifică proveniența înainte de executare.

Din folderul extrasei cu MediaToolkit.exe, în PowerShell, adaptează căile locale. Folderul final trebuie să fie nou, într-un director existent în afara pachetului inițial.

```powershell
.\prepare-private.ps1 -FFmpegBin 'C:\FFmpeg\bin' -Provenance 'C:\Verificare\runtime-provenance.json' -OutputFolder 'C:\Aplicatii\MediaToolkit'
```

Scriptul nu descarcă nimic. EXE verifică inventarul inițial și copiază într-un director temporar doar componentele din raport. Publică directorul după verificarea SHA-256 și a inventarului strict. Urmează diagnosticul local Windows, CPU, RAM și GPU, doctor, testele sintetice ale modulelor și proba Full HD pe profilul Echilibrat. Rapoartele sunt locale în directorul alăturat `MediaToolkit-checks-<id>`. Un eșec după asamblare păstrează pachetul pentru diagnostic. Nu îl considera validat până la trecerea testelor. Pentru repetare folosește un alt nume. Datele AdapterRAM raportate de driver pot fi aproximative. Verifică separat fluiditatea Netflix, miniaturile Explorer și sunetul FFplay pe PC. Untrunc și AI nu sunt incluse.

## Compararea profilurilor pe PC-ul țintă

Rulează toate cele trei profiluri pe același workload Full HD sintetic, unul după altul. Durata implicită este de 20 de secunde pentru fiecare profil. Raportul include timpul de codare și verificare, firele solicitate, încărcarea CPU agregată și memoria fizică disponibilă. Nu citește media personală, nu inspectează browserul și nu măsoară redarea Netflix.

```powershell
$report = Join-Path $PWD ('profile-comparison-' + [Guid]::NewGuid().ToString('N') + '.json')
$p = Start-Process -FilePath (Join-Path $PWD 'MediaToolkit.exe') -ArgumentList @('--compare-profiles', ('"' + $report + '"')) -Wait -PassThru
Get-Content -LiteralPath $report -Raw
$p.ExitCode
```

Opțional, ultimul argument reduce durata la 1–60 de secunde pentru fiecare profil, de exemplu `--compare-profiles raport.json 1`. Cod 0 înseamnă că toate trei au trecut fixture-ul. Cod 2 indică cel puțin o măsurare eșuată. Folosește o cale nouă pentru fiecare raport.
