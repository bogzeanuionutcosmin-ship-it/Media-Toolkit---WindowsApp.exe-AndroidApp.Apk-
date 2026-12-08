# Windows-first implementation — 2026-12-08

## Scope and sequence (owner-approved)
The owner explicitly authorized implementation, Windows to completion first, Android APK only afterward. All ten modules remain in scope. No Android implementation yet. No release or hardware acceptance yet.

## Technical decision for first vertical slice
Python 3.12 standard library (Tk lightweight native widgets, sqlite3 local journal/index, single worker thread, subprocess adapters). FFmpeg/ffprobe discovered from a local installation or tools directory, invoked without shell. No network service, paid API, modern GPU or giant ML model required. This is a pragmatic Windows candidate, not an assurance of compatibility with the actual i7-870/GT 420/Windows version; verify a Windows package and benchmark real hardware. Android will need separately selected platform UI/adapters after Windows completion; keep engines modular. Use a CPU-compatible FFmpeg build, validate licenses before distribution, do not bundle unverified binaries. Python runtime, FFmpeg and packaging licensing/version support must be verified before release.

## Resource constraints
- SQLite catalog on disk; batches 128/256/512 depending on profile, paginated reads, no full file list loaded into UI. Traversal skips links/junctions and generated folders; recursive scan is optional and off by default until the final contract is approved.
- Single bounded background queue (32 jobs), throttled snapshots at ~8 Hz, cancellation cooperative. FFmpeg subprocesses run below-normal priority on Windows and have thread/filter limits; real usage needs benchmark because codecs may have additional internal threads.
- Per operation persistent journal recorded before filesystem changes. In-volume moves avoid copying; collision no-overwrite. Cross-volume copy verification uses streaming SHA-256, with crash/conflict left as uncertain rather than deleting anything. Undo for moved/deleted files persists across restart. Folder handling, automatic reconciliation of uncertain operations, bounded retention, persistent job queue and pause/resume are still pending.
- First version of File Analyzer: format by extension (actual detected container not yet complete), resolution, duration brackets, FPS through ffprobe, safe moves. Unknown/failed probes remain in place; no assumption of corruption. Format validation and persistent detailed error report pending.
- UI menu lists 10 modules, explicitly marks unsupported modules. No mock presented as complete. No user media processed.

## Evidence
Local Linux Python 3.12.16 and FFmpeg 7.1.5 available. Eight synthetic tests pass: 5,001-file incremental inventory, recursive exclusions, cancel, serial queue, persisted undo after restart, collision protection, recoverable delete, file sorting. No UI render, Windows EXE, Windows test or actual-hardware benchmark yet. This is not a release.

## Windows milestone 2 — real media adapters (2026-12-08)
- Exact duplicate detection for video/photo, streaming SHA-256 only on candidate sizes; disk-backed digest groups, all group members moved via journal, unique files untouched. UI explicitly labels this exact-only foundation, not finished Rapid/Medie/Strict. Visual/partial matching, quality rankings, corruption proof and full renaming remain pending.
- FFmpeg CPU adapters: preliminary converter for 9 output containers, preserve original until a nonempty result is probed, then move original into destination; optional height/FPS; single file or folder, serial jobs. Not yet full format/codec/quality/target-size controls, remux optimization, or corruption recovery.
- Video Cut: keep a user-supplied time interval; reencoded output. Precise frame UI, remove mode and intro matching pending.
- Frame Extractor: PNG/JPG/WebP, all frames or interval/section, output directory named after source; disk reserve guard, no whole-video buffering; partial results retained. Preflight estimate and corruption fixture coverage pending.
- Thumbnail Fixer/Video Repair: manual lossless remux candidates only, not verified thumbnail repair or complete recovery. Original untouched. Recovery cascade, Corupte routing, OS thumbnail verification and Originale/Fixate organization pending.
- Video Enhance: conventional denoise, sharpness, contrast/luminance, 5-second preview export or full clip; no AI claims, preview comparison UI and other filters pending.
- UI exposes these preliminary operations and limitations. Media Sorter remains outstanding. GitHub Windows workflow added: tests + development PyInstaller EXE artifact, not release; FFmpeg is an external local requirement for the development EXE, not bundled. Actual packaging, Windows and target-hardware acceptance pending.
- Local Linux synthetic tests: **13 passed** including actual FFmpeg generated clip, exact duplicate hash grouping with same-size nonduplicate, undo, convert and original retention, trim, 20-frame extraction and remux/enhance preview. Compileall and diff checks pass. No personal media tested.

## Windows milestone 3 — persistent Media Sorter
- Per-source SQLite session, incremental initial scan, indexed next pending row and cached incremental counters (no full manifest or COUNT on every move). Each source keeps its own destinations and hotkeys. Only one 640x480 bounded PNG preview buffer; preview generated on the background worker via FFmpeg. File move, recoverable delete, skip, undo, create/select destination and click/keyboard action; Ctrl-free single keys, S/X/Z reserved. No heavy media work on UI thread.
- Remaining: real video playback, zoom, frame stepping, one-file prefetch, key customization including action keys, folder rename/delete, refreshing a prior session, crash reconciliation between session and operation journal, Windows GUI testing. Current UI is clearly preliminary.
- Local Linux tests: **15 passed**, including a genuine FFmpeg preview and destination/session persistence and undo across reopen; source-switch isolation. No Windows UI acceptance or release.

## Windows milestone 4 — CI portability and inventory benchmark
- Hosted run 47989741981 passed 12 of 13 tests; exact duplicate test raised OverflowError due to native Windows file identifiers exceeding signed 64-bit SQLite INTEGER. Fix: encode device/inode IDs as exact decimal TEXT in the ephemeral duplicate index, reconstruct Python integers before identity validation. No truncation or weakening of validation. Dedicated synthetic >100-bit identity test added; duplicate-group iteration now indexed by first ID.
- Local regression: **16/16 passed**. Hosted Windows revalidation pending.
- Synthetic Linux inventory-only benchmark: 25,000 empty .mp4 placeholders, all 25,000 catalog rows found, 1.348 seconds for scan plus paged traversal, 0.596 MiB peak Python traced allocations (not total RSS, not media hashing/decoding, not the user's CPU). Reproduce with `python tools/benchmark_catalog.py --count 25000`. Actual target-PC and full-analysis benchmark remaining.

## Windows milestone 5 — Windows CI success and bounded visual candidate discovery
- Hosted run 47990199628 on 25976b2 completed successfully: Windows tests, compile, PyInstaller development EXE and uploaded development artifact `MediaToolkit-Windows-dev` (12,772,219 bytes). It is not a standalone distribution with FFmpeg bundled, and is not acceptance on target PC. Earlier failures superseded by this verified run.
- Visual candidate discovery added for both photos and videos, with Rapid/Medie/Strict sample counts (3/7/15 per video), 128-bit grayscale perceptual fingerprint, flat-frame rejection, disk-backed band index and capped candidate set of 128 per file. Ordered temporal matches reduce isolated-frame false positives. A local CSV report records candidates, unresolved errors and index saturation are reported; originals are not moved by the visual prototype. This is intentionally a gated precursor to automatic probable grouping, not the finished spec. Differing-duration, crop, mirror, rotation, watermark, false positives and quality-based grouping need dedicated validation; cap saturation can miss true matches.
- FFmpeg/ffprobe local protocol whitelist restricts network protocol use. Windows Tk module-navigation smoke added (native Windows only); no claim of actual visual/video interaction testing.
- Local Linux tests: 18 passed including resized/reencoded genuine video and unrelated negative fixture, and resized PNG/JPG photo candidate; Windows UI smoke skipped on Linux. New native run pending.

## Windows milestone 6 — content detection and shared Corupte routing
- Hosted run 47990568673 on 39f94fb succeeded: **19/19** tests, including all ten native Tk screen smoke navigation, visual candidate fixtures, build and uploaded dev artifact. This validates the CI Windows environment, not the user's real PC or complete module requirements.
- File Analyzer Format now reads at most 4 KiB for common signatures (JPEG, PNG, GIF, BMP, TIFF, RIFF WEBP/AVI, ISO BMFF brands, EBML, FLV, Ogg, ASF); rarer/ambiguous inputs fall back to ffprobe. A mislabeled MP4 with AVI suffix is correctly classified into MP4 without re-encoding. Header detection classifies format; it is not integrity validation.
- Shared Corupte foundation: demonstrably empty video/photo inputs detected in exact duplicate and File Analyzer flows move into the same Corupte subfolder via the persistent undo journal. Other decoder errors remain unclassified, not automatically marked corrupt. Broader validated corruption cascade and shared routing across remaining modules still pending.
- Local Linux regression: 20 passed, 1 native Windows GUI smoke skipped; latest Windows CI pending. No APK, no release.
