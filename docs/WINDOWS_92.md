# Windows 92 — memorie comună, comparații și diagnostic

Solicitările din testarea proprietarului au prioritate. Plan înainte de implementare:

- O analiză Totală nouă va pregăti automat semnături distincte Rapid, Mediu și Lent din aceeași decodare. Modurile parțiale vor reutiliza intervalele compatibile din analiza totală. Nu prezint date Rapid drept eșantioane Mediu inexistente.
- Păstrez memoria existentă și permit chei stabile la mutare/redenimire, cu verificarea mărimii, timpului de modificare și a eșantioanelor de conținut. Nu reduc validarea modificărilor de conținut.
- Memorez confirmările și respingerile perechilor nemodificate și stabilizez memoria măsurătorilor de calitate la redenumire și actualizare de pachet. Păstrez confirmarea vizuală și pragurile; contorul Din memorie nu va însemna că etapa de comparare a fost deja făcută.
- Afișez o estimare provizorie a timpului rămas și înainte de 100 de fișiere. Explic separat pregătirea, compararea, confirmarea și calitatea.
- Bifarea Reîncearcă privește cache-ul erorilor. Pentru interfața de duplicate, fișierele media nerecuperate după eroare de conținut merg în folderul Corupte cu diagnostic distinct, inclusiv cazurile neconfirmate structural. Nu declar automat corupție certă; accesul, lipsa spațiului, timeout-ul și problemele de disc rămân pe loc. Simularea continuă să blocheze toate mutările.

Validez echivalența eșantioanelor multi-rate, reutilizarea fără decodare, invalidarea după editare, reluarea după mutare, cache-ul perechilor și clasificarea erorilor. Testele personale rămân locale și fără mutări independente de scanarea pornită de proprietar.

