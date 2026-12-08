# Media Toolkit — Windows & Android

Suită gratuită de utilitare media locale, pentru Windows (.exe) și Android (.apk), proiectată inclusiv pentru hardware modest.

**Stadiu: dezvoltare Windows autorizată la 2026-12-08; Android numai după finalizarea Windows.** Nu există încă release sau build validat pe hardware-ul țintă.

## Documentație oficială
- [Specificația funcțională](docs/MEDIA_TOOLKIT_SPEC.md) — toate cele 10 module și regulile aprobate.
- [Reguli de dezvoltare, performanță și siguranță](docs/DEVELOPMENT_RULES.md).
- [Plan de validare și criterii de acceptare](docs/VALIDATION_PLAN.md).
- [Jurnal de decizii și checkpoint](docs/DECISIONS_AND_PROGRESS.md).

Ramură de lucru: `main`. Proiect independent de alte aplicații.

## Dezvoltare Windows

[Checkpoint Windows](docs/WINDOWS_IMPLEMENTATION.md). Pornire din sursă cu Python 3.12: `python -m media_toolkit`. FFmpeg și ffprobe se instalează local sau se plasează în `tools/`. Teste: `python -m unittest discover -s tests -v`.

Pentru pachetul de dezvoltare, diagnosticul PC și configurarea offline a instrumentelor: [ghid Windows portabil](docs/WINDOWS_PORTABLE.md).
