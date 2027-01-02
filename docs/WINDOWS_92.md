# Windows 92 — memorie comună, comparații și diagnostic

Solicitările din testarea proprietarului au prioritate. Plan înainte de implementare:

- O analiză Totală nouă va pregăti automat semnături distincte Rapid, Mediu și Lent din aceeași decodare. Modurile parțiale vor reutiliza intervalele compatibile din analiza totală. Nu prezint date Rapid drept eșantioane Mediu inexistente.
- Păstrez memoria existentă și permit chei stabile la mutare/redenimire, cu verificarea mărimii, timpului de modificare și a eșantioanelor de conținut. Nu reduc validarea modificărilor de conținut.
- Memorez confirmările și respingerile perechilor nemodificate și stabilizez memoria măsurătorilor de calitate la redenumire și actualizare de pachet. Păstrez confirmarea vizuală și pragurile; contorul Din memorie nu va însemna că etapa de comparare a fost deja făcută.
- Afișez o estimare provizorie a timpului rămas și înainte de 100 de fișiere. Explic separat pregătirea, compararea, confirmarea și calitatea.
- Bifarea Reîncearcă privește cache-ul erorilor. Pentru interfața de duplicate, fișierele media nerecuperate după eroare de conținut merg în folderul Corupte cu diagnostic distinct, inclusiv cazurile neconfirmate structural. Nu declar automat corupție certă; accesul, lipsa spațiului, timeout-ul și problemele de disc rămân pe loc. Simularea continuă să blocheze toate mutările.

Validez echivalența eșantioanelor multi-rate, reutilizarea fără decodare, invalidarea după editare, reluarea după mutare, cache-ul perechilor și clasificarea erorilor. Testele personale rămân locale și fără mutări independente de scanarea pornită de proprietar.

Jurnalul rulării 90 încheiate la 02.01.2027 02:34:48: 11518 procesate, 979 erori, aproximativ 5h44. Distribuție: 454 refuzuri din cauza ratei de erori, 218 indicii de MP4 trunchiat, 178 antete necunoscute/moov absent, 64 decodări incomplete, 28 decodări repetat eronate, 14 moov absent, 8 antete WebM invalide, 6 date nevalide, 6 alte probleme și 3 durate lipsă. Zero mențiuni de carantină; 106 remuxări refuzate. Dintre cele șase probleme neclasificate, patru sunt lipsa unui interval comun întregului grup, una calitate neconcludentă și una FFprobe cod 1. Acestea nu dovedesc corupția clipului curent.

Teste locale trecute: totală către toate cele șase combinații mod/viteză fără decodare suplimentară, redenumire și invalidare la editare; egalitate binară între semnăturile multi-rate și extragerile independente, inclusiv intervale parțiale suprapuse; cache perechi și carantină selectivă; regresiile live, memorie și calitate. Traseul experimental de cadre PyAV a egalat probele sintetice, dar NU a egalat un clip real și a avut 1,032s față de 0,250s CLI la prima probă. Este dezactivat implicit în aplicație. FFmpeg rămâne autoritatea pentru cadre; accelerarea activă vine din memorare și eliminarea recalculelor, nu din acceptarea unor imagini diferite.

Nu este încă o versiune instalată. Desktop rămâne pe pachetul 90 până la verificarea CI și a noului executabil. Sunt necesare încă benchmarkul complet fără mutări și validarea finală a pachetului. Misiunea perceptuală extinsă rămâne deschisă.

