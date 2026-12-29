# Windows 72 — miniaturi direct în Explorer

## Utilizare

Selectați un fișier sau un folder în Thumbnail Fixer și apăsați Pornește. Pentru un folder se verifică doar nivelul selectat. Dacă Windows returnează deja o miniatură, clipul rămâne pe loc. Pentru un refuz confirmat se solicită din nou extragerea din cache-ul Windows. Abia apoi se încearcă reconstrucția containerului, iar pentru MP4 și M4V și o copertă internă dacă prima încercare nu dă miniatură. Nu se creează fișiere JPG separate. Imaginile deja existente din versiuni anterioare rămân intacte.

Fluxurile originale se copiază fără recodare. Doar coperta nouă este codificată dintr-un cadru, într-un container temporar. Se păstrează numele și extensia. Structura containerului, dimensiunea fișierului, data modificării și unele metadate pot diferi. Operația reușită nu are Undo. Pe un volum fără legături fizice, la surse cu legături multiple, piste complexe, date insuficiente sau erori de decodare, înlocuirea este refuzată. Restaurarea folosește o legătură temporară la original. Dacă o altă aplicație blochează restaurarea, consultați în CSV calea copiei .mt-original-*.bak.

## Verificări

Teste pe Windows cu video H.264 și audio AAC sintetice. Un refuz simulat a declanșat încorporarea, după care Windows Shell a confirmat miniatura candidatului și a căii finale, iar SHA-256 al fluxurilor originale a rămas identic. Refuzul final și anularea au restaurat conținutul inițial octet cu octet. Amprente diferite simulate au blocat înlocuirea. Confirmarea Shell verifică obținerea unei imagini de tip miniatură, fără a garanta modul de afișare în fiecare fereastră Explorer.

Plan înainte de implementare. Elimin salvarea JPEG separată. Încerc mai întâi reîmprospătarea și extragerea forțată prin Windows. Dacă lipsa persistă, testez o copie temporară în același format cu fluxurile copiate fără recodare. Pentru MP4/M4V încerc și copertă internă. Cer miniatură Shell reală pe candidat și după înlocuire, verific fluxurile originale prin SHA-256, decodare integrală, număr de cadre, durată și structură. Păstrez originalul până la confirmarea finală, revin la el la eșec. Fără intervenții pe colecția personală în timpul testelor.
