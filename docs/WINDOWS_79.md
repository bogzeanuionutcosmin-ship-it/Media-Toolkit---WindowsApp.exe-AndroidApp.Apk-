# Windows 79

## Livrare Windows 81

Două citiri directe de antet pot rula simultan cu două operații FFprobe, în limita locurilor de analiză selectate. Pentru MP4 fragmentat folosesc durata declarată de film dacă este disponibilă. Fișierele cu antet neacceptat trec la FFprobe. În analiza parțială încerc o fereastră anterioară cu 12 secunde dacă lipsesc cadrele. La erori de format eligibile încerc un MP4 temporar cu toate pistele copiate, verific fluxurile prin SHA-256 și decodarea audio/video strictă a copiei. Fișierul temporar este eliminat după extragerea semnăturii. Nu se înlocuiește sursa.

La Duplicate Video, un eșec de citire media asociat cu deteriorare structurală confirmată sau un fișier gol declanșează o mutare jurnalizată în Corupte din folderul sursă. Verificați în jurnal calea destinației. În Video Repair alegeți folderul Corupte și o destinație separată. Un timeout, o problemă de acces sau un codec incompatibil nu constituie singure dovadă de deteriorare. Scanarea Exacte compară octeții și poate omite diagnosticul de structură. Testele au inclus conflictul dintre o citire lentă și un MP4 trunchiat, o copie temporară MKV în MP4 și antete MP4 fragmentate.

Plan înainte de implementare. Testez un cititor local pentru antete MP4 în paralel cu FFprobe. Un singur cititor per fișier la un moment dat. Limitez accesul concurent la HDD, folosesc FFprobe la structură necunoscută și compar timpii și metadatele pe probe sintetice. Păstrez memoria scanărilor.
