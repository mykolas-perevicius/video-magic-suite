# Quick Test Guide

## Copy Scripts to Desktop for Easy Access

### For Windows (PowerShell):
```powershell
# Run this from WSL to copy to Windows desktop
cp -r /root/video-magic-suite /mnt/c/Users/miciu/Desktop/
```

### For WSL/Linux:
```bash
# Scripts are already at:
cd /root/video-magic-suite
ls -lah
```

## Test Each Version Quickly

### 1. Python Version Test
```bash
cd /root/video-magic-suite

# Test with your ARC Raiders video (adjust path)
python3 video-magic.py "/mnt/c/Users/miciu/Videos/ARC Raiders - 2025-11-06 3-06-05 PM.mp4" --youtube

# Or test with help to see all options
python3 video-magic.py --help
```

### 2. Bash Version Test
```bash
cd /root/video-magic-suite

# Test with your video
./video-magic.sh "/mnt/c/Users/miciu/Videos/ARC Raiders - 2025-11-06 3-06-05 PM.mp4" --youtube

# Or see help
./video-magic.sh --help
```

### 3. PowerShell Version Test (Run from Windows PowerShell)
```powershell
cd C:\Users\miciu\Desktop\video-magic-suite

# Test with your video
.\VideoMagic.ps1 -InputFile "C:\Users\miciu\Videos\ARC Raiders - 2025-11-06 3-06-05 PM.mp4" -YouTube

# Or see help
Get-Help .\VideoMagic.ps1 -Full
```

## Quick Comparison Test

Run all three on the same short clip:

```bash
# Create a 30-second test clip first
TEST_CLIP="/mnt/c/Users/miciu/Videos/test_30sec.mp4"

ffmpeg -i "/mnt/c/Users/miciu/Videos/ARC Raiders - 2025-11-06 3-06-05 PM.mp4" \
       -t 30 -c copy "$TEST_CLIP"

# Time each version
time python3 video-magic.py "$TEST_CLIP" --youtube
time ./video-magic.sh "$TEST_CLIP" --youtube

# Then test PowerShell version from Windows
```

## What to Look For

### ✅ Success Indicators:
- Script starts without errors
- Detects your GPU (if you have one)
- Creates output file(s)
- Video plays correctly
- Quality looks good
- Crop removed HUD properly
- Audio is normalized

### ❌ Problems to Report:
- Script crashes or errors
- GPU not detected (but you have one)
- Video quality issues
- Aspect ratio wrong
- Audio too loud/quiet
- Processing too slow
- File sizes too large

## Expected Output Files

For input: `"ARC Raiders - 2025-11-06 3-06-05 PM.mp4"`

You should get (depending on flags used):
- `ARC Raiders - 2025-11-06 3-06-05 PM_SwiftApex_YT1080p.mp4`
- `ARC Raiders - 2025-11-06 3-06-05 PM_SwiftApex_TT1080x1920.mp4`
- etc.

## Timing Reference

For your ~1.2GB ARC Raiders clip:
- **Expected time with GPU (NVENC):** 2-5 minutes
- **Expected time with CPU (x264):** 10-20 minutes

## Next Steps After Testing

1. **Note which version you prefer** (Python/Bash/PowerShell)
2. **Report any bugs or issues**
3. **Check output quality** - Does it look good for YouTube upload?
4. **Test multiple formats** - Try `--all-formats` on a short clip
5. **Let me know** - I'll fix bugs and add missing features
