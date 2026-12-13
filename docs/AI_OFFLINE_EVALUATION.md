# AI offline — evaluation only, not a shipped feature (2026-12-13)

The owner-approved confidentiality gate is binding. No ML runtime, model, download or remote service is integrated into the production application. The following candidate evaluation is for developers in an isolated test environment; no user media may be supplied. An offline run is not proof of OS isolation.

## Candidate order
1. Enhance: small ESPCN and FSRCNN 2x/3x/4x graphs using CPU OpenCV DNN super-resolution. Compare to bicubic and later the existing Lanczos baseline using synthetic fixtures, licensed validation material, PSNR/SSIM, temporal flicker, speed, peak working set and output correctness. Per-frame quality does not prove good video quality. The 32 MiB bound applies only to this lightweight benchmark, not package size.
2. Duplicate Video/Photo: evaluate compact MobileNet feature embeddings as additional candidate retrieval evidence; classification labels alone are not duplicate detection. Assess precision/recall, crop/rotation/watermark, hard negatives and temporal alignment. Never use embeddings alone for automatic movement or deletion.
3. Repair: defer generative restoration until separate quality, provenance and isolation validation; never present hallucinated pixels as recovered bytes.

OpenCV supports x86 CPU baseline/dispatch configuration; target i7-870 is older than AVX. Do not assume a wheel or runtime supports it. Verify the exact binary and dependencies on the physical PC; prefer an audited CPU-only build with compatible baseline. No model or version selected for release. No GPU assumption.

Primary references (candidate research only):
- https://docs.opencv.org/4.11.0/d9/de0/group__dnn__superres.html
- https://docs.opencv.org/4.13.0/dc/d69/tutorial_dnn_superres_benchmark.html
- https://github.com/opencv/opencv/wiki/CPU-optimizations-build-options
- https://github.com/opencv/opencv_zoo/blob/main/models/image_classification_mobilenet/README.md
- https://github.com/Saafke/FSRCNN_Tensorflow

Model-specific weights, license and provenance still require independent review. No automatic download, arbitrary pickle loading, custom operators or model-supplied code.

## Developer benchmark
In an isolated development environment with already installed audited OpenCV + NumPy (contrib required for neural candidate):
```powershell
python tools/ai_superres_benchmark.py --scale 2 --threads 1
python tools/ai_superres_benchmark.py --algorithm fsrcnn --scale 2 --threads 1 --model C:\audited-models\FSRCNN_x2.pb --sha256 <independently-reviewed-lowercase-sha256>
```
The second command is an illustrative template, not an approved hash/model. The script accepts no personal media, generates three bounded synthetic RGB fixtures, evaluates a bicubic baseline and optionally a hash-pinned local graph using OpenCV CPU backend, reports PSNR/timing/output dimensions, and removes its private temporary graph copy. No network operations are implemented, but third-party native library isolation is NOT enforced by this tool. Run in an independently isolated developer environment with process monitoring, no personal files accessible, and resource limits; do not activate any model in the production app until the approved privacy gate passes. No changes to firewall or machine settings are performed. The benchmark does not evaluate RAM, video flicker, real-media accuracy or user hardware yet.

## Synthetic CPU experiment — 2026-12-13

Stage 33 native run 49048492819 passed 200 tests and both frozen variants (995/998 files). In the Linux development environment, OpenCV 4.13.0 lacked dnn_superres, so no pretrained ESPCN/FSRCNN candidate was executed. Instead, the existing PyTorch 2.10.0+cpu installation executed tools/ai_cpu_experiment.py, a small residual convolution/pixel-shuffle network initialized and trained entirely on 24 generated patterns, tested on 8 separately seeded patterns. Two requested CPU threads, 80 iterations, 5,276 parameters. Mean PSNR bicubic 35.6381 dB, neural 36.1659 dB (+0.5278 dB); all eight test images improved. Batch inference time 0.000922 s bicubic vs 0.005231 s neural (including bicubic), training 0.5598 s, excluding import/startup. Very small 32x32 to 64x64 images; same synthetic distribution, no real videos, no generalization or target PC claim. No model persisted, no downloaded weights, no user media, no runtime dependency added. This is not a pretrained ESPCN/FSRCNN test or an OS isolation test. Raw metrics: docs/benchmarks/AI_CPU_SYNTHETIC_2026-12-13.json. Two parameter-bound tests added; Windows CI pending. Production AI stays disabled pending verified isolation, representative quality, licensing and hardware tests. Reproduce in a separate developer environment with preinstalled trusted CPU PyTorch using python tools/ai_cpu_experiment.py --steps 80 --threads 2.
