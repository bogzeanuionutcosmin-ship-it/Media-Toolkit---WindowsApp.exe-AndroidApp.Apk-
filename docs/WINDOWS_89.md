# Windows 89

CI 53133570836 a executat 383 de teste și a semnalat trei probleme ale verificării. Testul de scene similare cerea implicit modele de chipuri absente în CI; îl rulez explicit fără chipuri, funcția pe care o verifică. Testul miniaturilor simula diferențe de pachete, acum permise numai după dovada decodării identice; mut simularea la rezultatul verificării complete, păstrând testul cu fluxuri realmente diferite în test_streams88. Testul fragmentelor compara calea scurtă RUNNER~1 cu forma canonică, confundând clipul lung cu cel scurt; normalizez comparația de cale, fără a lărgi toleranța temporală.

Înaintea livrării verific aceste regresii, întreaga suită în CI și pachetul local. Versiunea 88 nu se promovează în locul celei 85 cât timp aceste verificări sunt eșuate. Întăresc și citirea cache-ului de calitate: valori finite, numerice, nenegative și versiune curentă; un cache invalid este recalculat, nu folosit la clasament.

Rămân deschise evaluarea perceptuală mai extinsă (ringing, banding, temporalitate, audio, HDR), calibrarea încrederii, reluarea integrală a unei analize de reclasificare și unificarea alegerii calității în vechiul motor de planuri. Nu declar misiunea completă finalizată.

CI 53134217377: 383 teste executate, OK cu 3 teste opționale omise; compilarea a dezvăluit că hook-ul modelelor cere MT_MODELS chiar și pentru build-ul de dezvoltare fără modele. Corectez hook-ul astfel încât lipsa setării să omită numai modelele opționale. Când MT_MODELS este setat, verificarea SHA-256 și includerea modelelor/licențelor rămân obligatorii. Pachetul privat 89 include modelele verificate. Compararea bytecode-ului înghețat cu sursele a trecut pentru cele 8 module schimbate. Testul local de previzualizare confirmă cele 17 coloane și filtrele.

CI 53134783221: succes complet, inclusiv cele două etape de build și runtime privat. Executabilul local are manifest strict cu 1372 de fișiere; doctor, acceptanță, pornire/închidere GUI și sesiune PyAV cu PATH limitat la System32 au trecut. Nu au fost publicate executabile.

