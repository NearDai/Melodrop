# Third-party software

Melodrop's own code is under the MIT License (see `LICENSE`).
The installer (`Melodrop-Setup.exe`) also ships the programs and libraries below, each under its own license.
Each Python package's license text is included in its `*.dist-info` folder inside `python\Lib\site-packages`.

## Programs

| Component | Version | License | Source |
|---|---|---|---|
| FFmpeg (essentials build by gyan.dev) | 9.0.2 | GPL v3 | https://ffmpeg.org/download.html · build: https://www.gyan.dev/ffmpeg/builds/ |
| Node.js | 24.13.0 | MIT | https://github.com/nodejs/node (license: https://github.com/nodejs/node/blob/main/LICENSE) |
| Python | 3.12.10 | PSF License | https://www.python.org (license text: `python\LICENSE.txt`) |

FFmpeg is included as a separate program (`app\bin\ffmpeg.exe`) that Melodrop runs as its own process.
Its complete source code is available from the links above.

## Python packages in the installer

| Package | License |
|---|---|
| yt-dlp, yt-dlp-ejs | Unlicense |
| customtkinter, darkdetect | MIT |
| tkinterdnd2 (with tkdnd) | MIT / BSD |
| Pillow | MIT-CMU (HPND) |
| NumPy | BSD-3-Clause |
| onnxruntime-directml | MIT |
| pygame (with SDL) | LGPL 2.1 (SDL: zlib) |
| soundfile (with libsndfile) | BSD-3-Clause (libsndfile: LGPL 2.1) |
| flatbuffers, protobuf, packaging, cffi, pycparser, certifi, typing-extensions, pip | Apache-2.0 / BSD / MIT / MPL-2.0 (see each package) |

## Downloaded later by the program (not in the installer)

When the user downloads an add-on, Melodrop installs PyTorch (BSD-3-Clause), audio-separator (MIT) and their
dependencies with pip, and downloads AI models from Hugging Face:

| Model | Author |
|---|---|
| UVR-MDX-NET Inst HQ 3 (bundled fast model) | Ultimate Vocal Remover project |
| MelBand RoFormer Vocals | Kimberley Jensen |
| BS-RoFormer (ep 317) | viperx |
| MelBand RoFormer De-Reverb | anvuew |
| MelBand RoFormer Denoise | aufr33 |
| Mel-RoFormer Karaoke | aufr33 & viperx |

The models remain the work of their authors and are used under the terms they published them with.
