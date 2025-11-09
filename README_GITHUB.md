# VideoMagic Pro - Ultimate Video Processing Suite

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.7+](https://img.shields.io/badge/python-3.7+-blue.svg)](https://www.python.org/downloads/)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-required-green.svg)](https://ffmpeg.org/)

**Professional video processing suite optimized for gaming content creators.**

Combines the best features from multiple video processing workflows into one powerful, GPU-accelerated toolkit.

## 🎯 Key Features

- **🚀 GPU Acceleration** - NVIDIA NVENC, Intel QSV, AMD AMF support
- **⚡ Near-Realtime Processing** - 0.94x realtime with EXCELLENT quality
- **🎨 Smart Cropping** - Automatically removes HUD from ultrawide footage
- **📊 Multiple Quality Presets** - From excellent to true lossless
- **🎵 Audio Normalization** - YouTube-ready loudness (−16 LUFS)
- **📱 Multi-Platform Exports** - YouTube, TikTok, Instagram, Reels
- **📈 Performance Tracking** - Built-in metrics and logging
- **🖥️ Cross-Platform** - Python, Bash, PowerShell versions

## 🎬 Perfect For

- Gaming content creators (especially ultrawide gameplay)
- YouTube video preparation
- Social media multi-platform posting
- Professional video processing workflows
- Anyone needing fast, high-quality video encoding

## ⚡ Quick Start

### Installation

```bash
# Install FFmpeg (required)
# Ubuntu/Debian/WSL
sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Windows
winget install Gyan.FFmpeg
```

### Basic Usage

```bash
# ULTRA mode - Recommended (near-realtime, excellent quality)
python3 video-magic-ultra.py input.mp4 --quality excellent

# Standard mode - Multi-platform exports
python3 video-magic.py input.mp4 --youtube --tiktok --instagram

# Bash version - For automation
./video-magic.sh input.mp4 --youtube --all
```

## 📊 Performance

Tested on **NVIDIA GPU** with **NVENC** encoding:

| Quality Level | Speed | Output Size | Use Case |
|--------------|-------|-------------|----------|
| **EXCELLENT** ⭐ | **0.94x** | Medium | **YouTube uploads** |
| NEAR-LOSSLESS | 0.75x | Large | Archival/editing |
| LOSSLESS | 0.52x | Very Large | Paranoid archival |

**Example:** 3-minute 1080p60 video processes in ~3.2 minutes (EXCELLENT quality)

## 🎮 Optimized For Gaming Content

Originally designed for **ARC Raiders** ultrawide gameplay:
- **Smart 8% crop** removes HUD/UI elements
- **Preserves center action** while eliminating distractions
- **Maintains 60 FPS** for smooth gameplay
- **YouTube-optimized** quality settings

Works great with any game footage!

## 📦 What's Included

### Scripts

- **`video-magic-ultra.py`** - Optimized for maximum quality + performance ⭐
- **`video-magic.py`** - Full-featured with multi-platform exports
- **`video-magic.sh`** - Bash version for automation/scripting
- **`VideoMagic.ps1`** - PowerShell version for Windows native

### Documentation

- **`README.md`** - Complete user documentation
- **`QUICK_TEST.md`** - Quick start testing guide
- **`logs/performance_optimization.log`** - Detailed optimization process

## 🔧 Options

### video-magic-ultra.py (Recommended)

```bash
python3 video-magic-ultra.py input.mp4 [options]

Options:
  --quality {excellent,near-lossless,lossless}  Quality preset (default: excellent)
  --crop N                                      Crop percentage from edges (default: 8)
  -o, --output-dir DIR                          Output directory

Examples:
  # Best quality/speed balance
  python3 video-magic-ultra.py gameplay.mp4 --quality excellent

  # Near-lossless for archival
  python3 video-magic-ultra.py clip.mp4 --quality near-lossless --crop 10
```

### video-magic.py (Multi-Platform)

```bash
python3 video-magic.py input.mp4 [options]

Options:
  --youtube          Export YouTube 16:9 (1080p)
  --tiktok           Export TikTok 9:16 (1080x1920)
  --instagram        Export Instagram 1:1 (1080x1080)
  --reels            Export Reels 4:5 (1080x1350)
  --cinematic        Export Cinematic 21:9 (3840x1600)
  --all-formats      Export all formats
  --crop N           Crop percentage (default: 8)
  --preset {quality,balanced,fast}  Encoding preset

Examples:
  # Multiple platforms
  python3 video-magic.py clip.mp4 --youtube --tiktok --instagram

  # All formats at once
  python3 video-magic.py gameplay.mp4 --all-formats
```

## 🏗️ Technical Details

### Encoding Settings (ULTRA EXCELLENT)

- **Encoder:** NVIDIA NVENC (or x264 fallback)
- **Preset:** p6 (high quality, fast)
- **QP:** 15 (excellent visual quality)
- **Features:** Spatial AQ, Temporal AQ, RC Lookahead (32)
- **Audio:** AAC 320kbps, −16 LUFS normalization
- **Scaling:** Lanczos (highest quality)
- **Sharpening:** Unsharp mask (optimized for YouTube)

### Processing Pipeline

1. **Smart Crop** - Center-focused crop removes HUD/UI
2. **High-Quality Scale** - Lanczos scaling to target resolution
3. **Sharpening** - Subtle enhancement for online viewing
4. **Format Normalization** - YUV420p for maximum compatibility
5. **FPS Conversion** - Smooth 60 FPS output
6. **Audio Normalization** - EBU R128 loudness standards
7. **GPU Encoding** - NVENC hardware acceleration

## 📈 Performance Metrics

Built-in performance tracking provides:
- Processing time
- Speed ratio (realtime comparison)
- File size analysis
- Compression statistics
- Encoder information

Results saved to `perf_log_*.txt` for analysis.

## 🎓 Use Cases

### Content Creators
- Process gaming footage for YouTube
- Create multi-platform content from single source
- Maintain high quality while meeting platform requirements
- Fast iteration for testing crops/edits

### Professional Workflows
- Batch process multiple clips
- Archive footage with near-lossless quality
- Integrate into automated pipelines
- Cross-platform video preparation

## 🤝 Contributing

This project consolidates multiple video processing workflows. Contributions welcome!

### Development Setup

```bash
git clone https://github.com/YOUR_USERNAME/video-magic-suite.git
cd video-magic-suite

# Install optional dependencies for better UI
pip install rich

# Run tests
python3 video-magic-ultra.py test_input.mp4 --quality excellent
```

## 📝 License

MIT License - See LICENSE file for details

## 🙏 Acknowledgments

Combines features and optimizations from:
- arc_magic.sh (smart crop pipeline)
- gamecut.py (interactive CLI)
- one-video-matrix.ps1 (CSV-based audio mixing)
- ArcMagicPro.ps1 (modular architecture)

Special thanks to the FFmpeg team for their incredible tool.

## 📞 Support

For issues, questions, or feature requests, please open an issue on GitHub.

---

**Made for content creators who demand quality and speed.** 🎮🎬

