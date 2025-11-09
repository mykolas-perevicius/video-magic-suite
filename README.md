# VideoMagic Pro - Ultimate Video Processing Suite

**Version:** 1.0.0
**Status:** Ready for Testing

## 📁 What's in This Folder

This suite combines features from all your video processing scripts:
- `arc_magic.sh` - Smart crop-first pipeline
- `gamecut.py` - Interactive CLI with rich UI
- `one-video-matrix.ps1` - CSV-based audio mixing
- `ArcMagicPro.ps1` - Modular architecture

## 🎯 Three Versions Available

### 1. **video-magic.py** (Python) - Recommended for Linux/WSL
- **Best for:** Interactive use, rich progress bars
- **Requires:** Python 3.7+, ffmpeg
- **Optional:** `pip install rich` for better UI

```bash
# Basic usage
python3 video-magic.py input.mp4

# Multi-platform export
python3 video-magic.py input.mp4 --youtube --tiktok --instagram

# Custom settings
python3 video-magic.py input.mp4 --crop 10 --preset balanced --all-formats
```

### 2. **video-magic.sh** (Bash) - Best for Automation
- **Best for:** Scripts, cron jobs, minimal dependencies
- **Requires:** bash, ffmpeg
- **Features:** Progress bars, parallel exports

```bash
# Make executable (first time)
chmod +x video-magic.sh

# Basic usage
./video-magic.sh input.mp4

# Multi-platform
./video-magic.sh input.mp4 --youtube --tiktok --instagram

# Custom crop
./video-magic.sh input.mp4 --crop 10 --preset balanced --all
```

### 3. **VideoMagic.ps1** (PowerShell) - Best for Windows
- **Best for:** Windows users, GUI progress
- **Requires:** PowerShell 5.1+, ffmpeg
- **Features:** Parallel jobs, colorful output

```powershell
# Basic usage
.\VideoMagic.ps1 -InputFile "input.mp4"

# Multi-platform export
.\VideoMagic.ps1 -InputFile "input.mp4" -YouTube -TikTok -Instagram

# All formats with custom crop
.\VideoMagic.ps1 -InputFile "input.mp4" -AllFormats -CropPercent 10 -Preset balanced
```

## 🚀 Quick Start

### Test with Your ARC Raiders Video

```bash
# Copy one of your test videos to this folder first
cd /root/video-magic-suite

# Test Python version
python3 video-magic.py ~/Videos/your-video.mp4 --youtube

# Test Bash version
./video-magic.sh ~/Videos/your-video.mp4 --youtube

# Test PowerShell version (on Windows)
.\VideoMagic.ps1 -InputFile "C:\Users\miciu\Videos\your-video.mp4" -YouTube
```

## 🎨 Features Comparison

| Feature | Python | Bash | PowerShell |
|---------|--------|------|------------|
| Smart Crop (center-focused) | ✅ | ✅ | ✅ |
| GPU Detection (NVENC/QSV/AMF) | ✅ | ✅ | ✅ |
| YouTube 16:9 Export | ✅ | ✅ | ✅ |
| TikTok 9:16 Export | ✅ | ✅ | ✅ |
| Instagram 1:1 Export | ✅ | ✅ | ✅ |
| Reels 4:5 Export | ✅ | ❌ | ✅ |
| Cinematic 21:9 Export | ✅ | ❌ | ✅ |
| Parallel Processing | ✅ | ✅ | ✅ |
| Progress Bars | ✅ (rich) | ✅ (custom) | ✅ (native) |
| Audio Loudness Normalization | ✅ | ✅ | ✅ |
| Unique File IDs | ✅ | ✅ | ✅ |
| Quality Presets | ✅ | ✅ | ✅ |

## ⚙️ Command Line Options

### Common Options (all versions)

| Option | Description | Default |
|--------|-------------|---------|
| `--crop N` | Crop percentage from edges | 8% |
| `--preset quality\|balanced\|fast` | Encoding quality | quality |
| `--youtube` | Export 16:9 1080p | - |
| `--tiktok` | Export 9:16 1080x1920 | - |
| `--instagram` | Export 1:1 1080x1080 | - |
| `--all` / `--all-formats` | Export all formats | - |
| `--help` | Show help | - |

## 🔧 Installation Requirements

### For All Versions
```bash
# Ubuntu/Debian/WSL
sudo apt update && sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Windows (PowerShell as Admin)
winget install Gyan.FFmpeg
```

### Python-Specific (Optional but Recommended)
```bash
pip3 install rich  # For better progress bars and colors
```

## 📊 What Gets Created

When you run any version, you'll get:

```
your-video_SwiftApex_YT1080p.mp4          # YouTube 16:9 (if --youtube)
your-video_SwiftApex_TT1080x1920.mp4      # TikTok 9:16 (if --tiktok)
your-video_SwiftApex_IG1080x1080.mp4      # Instagram 1:1 (if --instagram)
your-video_SwiftApex_REELS1080x1350.mp4   # Reels 4:5 (if --reels)
your-video_SwiftApex_CIN3840x1600.mp4     # Cinematic 21:9 (if --cinematic)
```

Each filename includes:
- Original name
- Unique ID (SwiftApex, MegaStorm, etc.)
- Format identifier
- All at YouTube-optimized quality

## 🎯 Testing Checklist

When you test, check for:

- [ ] **GPU Detection** - Does it find your NVIDIA card?
- [ ] **Crop Quality** - Does the 8% crop remove HUD nicely?
- [ ] **Export Quality** - Do videos look sharp on YouTube?
- [ ] **Audio** - Is loudness normalized properly?
- [ ] **File Sizes** - Are they reasonable (not too big/small)?
- [ ] **Processing Speed** - How long for your typical clip?
- [ ] **Aspect Ratios** - Do TikTok/Instagram crops look good?

## 🐛 Known Limitations (For Testing)

1. **Audio mixing not yet implemented** - Coming in v1.1
   - SFX CSV
   - Music CSV
   - Voice priority ducking

2. **Text overlays not yet implemented** - Coming in v1.1
   - Subtitles burning
   - Custom text overlays
   - Watermarks

3. **MGS Alert effect** - Needs testing
   - Freeze frame
   - Zoom
   - Sound cue

4. **Parallel exports** - Test if it actually speeds things up

## 📝 Test Results Template

When you test, note:

```
Test Date: ___________
Version Tested: Python / Bash / PowerShell
Input Video: __________
Input Size: _____ MB
Input Duration: _____ seconds

Results:
- GPU Detected: Yes / No (_____)
- Processing Time: _____ seconds
- Output Quality: Excellent / Good / Fair / Poor
- File Size: _____ MB (___% of original)
- Crop Accuracy: Perfect / Good / Needs Adjustment
- Audio Quality: Excellent / Good / Fair / Poor

Issues Found:
1.
2.
3.

What Worked Well:
1.
2.
3.
```

## 🔍 Troubleshooting

### "FFmpeg not found"
- Install ffmpeg (see Installation Requirements above)
- On Windows: Add `C:\ffmpeg\bin` to PATH

### "GPU not detected"
- Make sure you have latest GPU drivers
- NVIDIA: Download from nvidia.com
- Intel: Check for Intel Media SDK
- AMD: Check for AMD AMF support

### "Script won't run"
- Python: `chmod +x video-magic.py`
- Bash: `chmod +x video-magic.sh`
- PowerShell: `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser`

### "Out of memory"
- Reduce `--parallel` to 1
- Use `--preset fast` instead of quality
- Close other applications

## 🚀 Next Steps After Testing

Once you've tested and are happy:
1. Let me know what works/doesn't work
2. I'll fix any bugs you find
3. We'll add the advanced features (audio mixing, overlays, etc.)
4. Push to GitHub with full documentation

## 📧 Feedback

Test each version and let me know:
- Which version do you prefer?
- Any crashes or errors?
- Quality issues?
- Feature requests?
- Performance problems?

---

**Generated:** $(date)
**For:** Mykolas (miciu)
**Purpose:** Video editing workflow optimization
