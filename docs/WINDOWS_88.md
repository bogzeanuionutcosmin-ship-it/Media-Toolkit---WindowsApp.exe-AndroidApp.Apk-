# Windows 88 — plan de lucru

Continui testul integral fără mutări și misiunea de reclasificare. Corectez coliziunea sufixului ab în familiile mari, afișez diagnosticul explicit pentru rata excesivă de erori la decodare și păstrez toate fișierele originale. Separ testul decodorului opțional PyAV de testul fallback FFmpeg pentru a evita o regresie CI atunci când acel modul lipsește.

Extind metadatele și tabelul de comparare cu indicatori vizuali măsurați și proveniența bitrate-ului. Indicatorii fără referință rămân estimări, nu dovadă a fidelității față de original. Cadrele aproape negre și tranzițiile comune fără detalii nu vor decide clasamentul. Calitatea neconcludentă necesită verificare manuală.

Pentru schimbarea containerului păstrez comparația rapidă a fluxurilor comprimate. Dacă încadrarea pachetelor diferă, compar suplimentar SHA-256 al tuturor cadrelor decodate fără duplicare de cadre și al tuturor probelor audio în float64, nu accept pur și simplu diferența. Originalul rămâne neatins dacă verificarea eșuează. Un mesaj de integritate metadate nu echivalează cu o decodare integrală.

CI 52996054653 a eșuat cu FFmpeg 9.1 Essentials: lipsesc NumPy/OpenCV/PyAV, două regresii media (fragmentul median sintetic și verificarea remux). Instalez dependențele de test și fixez explicit FFmpeg Full 9.0.2, versiunea folosită de pachetul privat pe PC. Nu declar compatibilitatea cu 9.1 rezolvată prin schimbarea versiunii. Pachetul versionat este disponibil la https://community.chocolatey.org/packages/ffmpeg-full/9.0.2 . CI verifică și versiunea efectivă din PATH.

Verificare locală Video157: fișierul mic actual este AV1, cel mare H.264, ambele 1920×1080/30 fps/4398,4 secunde. Scorurile relative pe cele cinci cadre sunt 100 și 99,962; nu justifică un câștigător vizual cert, iar bitrate-ul între codecuri nu decide. Nicio redenumire aplicată. Video148 are un singur exemplar în folderul rezultat verificat, astfel încât perechea reală nu este validată complet.

Testul pe colecția personală: 10611 fișiere, 4162,75 secunde, 9634 din memorie, 2 perechi candidate, 974 erori, zero mutări. Cele 448 diagnostice anterior neclasificate sunt mesaje FFmpeg «Decode error rate ... exceeds maximum», nu erori FFprobe și nu dovadă că lipsesc codecuri. Numele personale și cadrele rămân locale. Rularea este Parțială/Rapid/Maxim/Auto și nu demonstrează exhaustivitatea analizei totale.

