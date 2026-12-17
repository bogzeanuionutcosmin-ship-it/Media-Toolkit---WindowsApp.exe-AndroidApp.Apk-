# Media Toolkit — Windows & Android

Suită gratuită de utilitare media locale, pentru Windows (.exe) și Android (.apk), proiectată inclusiv pentru hardware modest.

**Stadiu: dezvoltare Windows autorizată la 2026-12-08; Android numai după finalizarea Windows.** Nu există încă release sau build validat pe hardware-ul țintă.

## Documentație oficială
- [Specificația funcțională](docs/MEDIA_TOOLKIT_SPEC.md) — toate cele 10 module și regulile aprobate.
- [Reguli de dezvoltare, performanță și siguranță](docs/DEVELOPMENT_RULES.md).
- [Plan de validare și criterii de acceptare](docs/VALIDATION_PLAN.md).
- [Jurnal de decizii și checkpoint](docs/DECISIONS_AND_PROGRESS.md).

Ramură de lucru: `main`. Proiect independent de alte aplicații.

## Predare Codex (2026-12-17)

[**Misiune autonomă**](docs/CODEX_MISSION.md) · [Handoff tehnic și backlog complet](docs/CODEX_HANDOFF_2026-12-17.md). Ultimul checkpoint de cod verificat: `61a10c7`, 282/282 teste (CI 49914252811). Windows pentru PC-ul proprietarului, fără release public; Android ulterior acceptării Windows.

## Dezvoltare Windows

[Checkpoint Windows](docs/WINDOWS_IMPLEMENTATION.md). Pornire din sursă cu Python 3.12: `python -m media_toolkit`. FFmpeg și ffprobe se instalează local sau se plasează în `tools/`. Teste: `python -m unittest discover -s tests -v`.

Pentru pachetul de dezvoltare, diagnosticul PC și configurarea offline a instrumentelor: [ghid Windows portabil](docs/WINDOWS_PORTABLE.md).

## Compararea profilurilor Windows

Pe PC-ul țintă, rulează `py -3.12 -m media_toolkit --compare-profiles <raport-json-nou>`. Comanda execută același workload Full HD generat local, secvențial în Economic, Echilibrat și Maxim, și raportează timpul și resursele sistemului. Durata implicită este de 20 de secunde pentru fiecare profil. Ultimul argument poate seta o durată între 1 și 60 de secunde. Comanda nu citește media personală, nu inspectează browserul și nu măsoară redarea Netflix. Folosește o cale nouă pentru fiecare raport.
