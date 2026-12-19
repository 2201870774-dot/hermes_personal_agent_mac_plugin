# Third-Party Notices & Attributions

This project builds upon and draws inspiration from the following open-source projects and libraries:

## Core Libraries (Bundled via npm)
- **React & React DOM** (MIT License) — UI framework for Dashboard 2.0
- **Three.js** (MIT License) — WebGL 3D rendering engine
- **@pixiv/three-vrm & @pixiv/three-vrm-animation** (MIT License) — VRM 0.x/1.0 avatar rendering, BlendShape mapping, and `.vrma` animation playback
- **Tailwind CSS** (MIT License) — Utility-first CSS framework
- **Lucide React** (ISC License) — Icon set
- **Vite & vite-plugin-singlefile** (MIT License) — Offline single-HTML bundler

## Architecture & Feature References
- **[momori777/Artemis](https://github.com/momori777/Artemis)** (Apache License 2.0) — Desktop companion backchanneling during LLM thinking latency, segmented TTS playback queue, Web Audio API dual-band (RMS + >2kHz) real-time lip-sync, and local GPT-SoVITS HTTP integration patterns.
- **UI & Companion Design Inspirations**:
  - `Mai-with-u/MaiBot-Dashboard`
  - `AstrBotDevs/AstrBot`
  - `OpenTech-Lab/openmemory`
  - `moeru-ai/airi`

## Excluded Assets Notice
This repository **does not distribute** third-party voice model weights (e.g. GPT-SoVITS checkpoints), proprietary character 3D models (`.vrm`), or commercial `.vrma` animation packs. Users should supply their own legally licensed local assets under `~/.hermes/assets/` and configure paths via `.env`.
