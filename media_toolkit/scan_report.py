"""Readable, local diagnostics for duplicate scans."""
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import monotonic
from .thumbnail_diagnostics import explain_missing

def diagnose(path,error):
    msg=str(error).lower()
    if 'porțiune comună absentă' in msg:
        return 'Grup fără interval comun tuturor membrilor','Fragmentele pot aparține aceluiași clip lung, fără suprapunere între ele. Necesită revizuirea grupului; aceasta nu dovedește corupția fișierului.'
    if 'calitate vizuală incertă' in msg:
        return 'Calitate neconcludentă','Sunt prea puține cadre comparabile pentru alegerea sigură a liderului. Păstrează clipul și compară manual; nu este o dovadă de corupție.'
    if 'non-monotonic dts' in msg:
        return 'Timestampuri neordonate · remux refuzat','Refacerea containerului a eșuat. Păstrează originalul pentru diagnostic și verifică sincronizarea; nu forța acceptarea unei copii neverificate.'
    code=getattr(error,'winerror',None)
    if code in (32,33) or 'winerror 32' in msg:
        return 'Fișier blocat','Închide playerul sau aplicația care folosește clipul și reia scanarea.'
    if code in (39,112) or getattr(error,'errno',None)==28 or 'no space left' in msg:
        return 'Spațiu insuficient','Verifică spațiul liber pe sursă și pe discul de sistem înainte de reluare.'
    if code in (21,23,1117,1167) or 'input/output error' in msg:
        return 'Eroare de citire pe disc','Verifică alimentarea și cablul discului. Salvează o copie lizibilă înainte de reparații.'
    if isinstance(error,FileExistsError):
        return 'Destinație ocupată','Verifică numele din folderul de duplicate și jurnalul de mutări înainte de reluare.'
    if isinstance(error,PermissionError) or 'permission denied' in msg or 'winerror 5' in msg:
        return 'Acces refuzat','Verifică permisiunile de citire și, la mutare, de scriere în folderul destinație.'
    if isinstance(error,FileNotFoundError) or 'no such file' in msg:
        return 'Cale indisponibilă','Verifică litera discului, calea și eventualele mutări recente.'
    if 'indisponibil. instalează ffmpeg' in msg:
        return 'Instrument lipsă','Rulează Diagnostic PC și verifică FFmpeg și FFprobe din tools.'
    if 'schimbat' in msg:
        return 'Sursă schimbată','Așteaptă încheierea copierii sau editării și reia inventarul.'
    if 'timp maxim' in msg:
        return 'Limită de timp depășită','Reîncearcă cu 1 sau 2 fișiere simultan și verifică viteza discului.'
    if 'moov atom not found' in msg:
        hint=explain_missing(path)
        if 'trunchiat' in hint:
            return 'MP4 trunchiat · index moov negăsit','Verifică finalizarea transferului și recopiază sursa. Pentru recuperare parțială încearcă Video Repair cu un clip valid de la aceeași cameră.'
        if 'nerecunoscut' in hint:
            return 'Antet necunoscut · moov negăsit','Verifică formatul real și aplicația de origine. Dacă fișierul este protejat, exportă-l din aplicația care l-a creat.'
        return 'Index MP4 moov negăsit','Verifică dacă descărcarea este completă. Recopiază sursa sau încearcă Video Repair cu un clip valid de la aceeași cameră. Recuperarea depinde de datele rămase.'
    if 'niciun flux vizual' in msg:
        return 'Flux video nedetectat','Verifică dacă fișierul conține doar audio sau o copertă și verifică extensia.'
    if 'durată necunoscută' in msg:
        return 'Durată indisponibilă','Verifică durata în MediaInfo. Dacă se redă, încearcă refacerea indexului pe o copie.'
    if 'ebml header parsing failed' in msg:
        return 'Antet WebM sau Matroska invalid','Verifică formatul și descarcă din nou o copie completă.'
    if 'decode error rate' in msg and 'exceeds maximum' in msg:
        return 'Rată excesivă de erori la decodare','FFmpeg nu a putut decoda suficient din flux. Verifică zona indicată cu Video Repair; nu este o eroare FFprobe. Nu forța acceptarea cadrelor deteriorate și nu înlocui originalul fără verificare.'
    if any(x in msg for x in ('header damaged','reference count overflow','no frame!','error while decoding','packet to decoder','limita diagnosticelor')):
        return 'Erori repetate la decodare','Verifică redarea în zona indicată și diagnosticul Video Repair pe o copie.'
    if 'segment nedecodat' in msg or 'invalid nal' in msg or 'partial file' in msg:
        return 'Decodare incompletă','Verifică redarea la poziția indicată și folosește Video Repair pe o copie.'
    if 'invalid data' in msg or 'invalid argument' in msg:
        return 'Format sau date nevalide, cauză incertă','Verifică formatul real și integritatea descărcării. Încearcă diagnosticul din Video Repair.'
    if 'decoder' in msg or 'codec' in msg:
        return 'Posibilă incompatibilitate de codec','Identifică pista în MediaInfo și verifică suportul decodorului FFmpeg.'
    return 'Cauză neconfirmată','Verifică mesajul tehnic și repetă pe un singur fișier pentru a izola etapa.'


class Report:
    def __init__(self,log,root,kind,mode,speed,limit):
        self.started=monotonic()
        self.log=log
        self.counts=Counter()
        from . import __version__
        self.log.write(f'MediaToolkit {__version__} · {datetime.now():%d.%m.%Y %H:%M:%S}\nFolder {root}\n{kind} · {mode} · {speed} · simultan la pornire {limit()}\n')
        self.log.flush()

    def record(self,path,stage,error):
        reason,action=diagnose(path,error)
        self.counts[reason]+=1
        try:size=f'{Path(path).stat().st_size:,} octeți'
        except OSError:size='dimensiune indisponibilă'
        hint=explain_missing(path) if any(x in str(error).lower() for x in ('moov','invalid data','segment nedecodat','durată necunoscută')) else ''
        self.log.write(f'\n#{sum(self.counts.values())} · {datetime.now():%H:%M:%S} · {reason}\nFișier   {path}\nMărime   {size}\nEtapă    {stage}\n')
        if hint:self.log.write(f'Structură   {hint}\n')
        self.log.write(f'Ce poți face   {action}\nMesaj tehnic   {type(error).__name__} {error}\n')
        self.log.flush()

    def finish(self,state,done,total):
        self.log.write(f'\nDurată măsurată: {monotonic()-self.started:.3f} secunde\n')
        self.log.write(f'\n{state} · {done}/{total} procesate · {sum(self.counts.values())} erori\n')
        for reason,count in self.counts.most_common():
            self.log.write(f'{count} × {reason}\n')
        self.log.flush()
