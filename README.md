# VideoMagic

Export H.264 MP4s from a local video with Python 3.9+ and FFmpeg (including
ffprobe, libx264 and AAC) on your PATH. Use an FFmpeg build with libass for
subtitles and minterpolate for motion interpolation.

```sh
python3 video-magic.py "my clip.mp4" --youtube --tiktok -o exports
python3 video-magic.py clip.mp4 --all-formats --crop 0 --fps 30 --preset fast
python3 video-magic.py clip.mp4 --ultra --quality excellent
python3 video-magic.py clip.mp4 --max --no-gpu
python3 video-magic.py --help
```

With no format selected, you get a 1080-pixel-high `clip_ENHANCED.mp4` at
the cropped display ratio. Max and Ultra default to YouTube. Combine flags
or use `--all-formats` for all five center crops with square pixels.

| Flag | Pixels | Display ratio |
| --- | --- | --- |
| `--youtube` | 1920×1080 | 16∶9 |
| `--tiktok` | 1080×1920 | 9∶16 |
| `--instagram` | 1080×1080 | 1∶1 |
| `--reels` | 1080×1350 | 4∶5 |
| `--cinematic` | 3840×1600 | 12∶5 |

- `--crop N` trims N percent from **each horizontal side** before framing
  (0–49, default 8). `--fps N` sets a constant rate (default 60).
- CPU x264 is the default. `--preset quality|balanced|fast` controls encoding
  speed and standard quality. Hardware requires an explicit
  `--encoder nvenc|qsv|amf` and a working device.
- `--ultra` adds stronger sharpening and a performance log. `--quality`
  selects Ultra with `excellent`, `near-lossless` (default) or `lossless`.
  `--max` deinterlaces flagged frames, sharpens and interpolates motion.
  Max and lossless Ultra encode the **filtered video** losslessly with x264.
  Use `--interpolate` or `--metrics` separately with any profile.
- Audio tracks stay separate and are loudness-normalized to 48 kHz AAC.
  Silent inputs stay silent unless you add audio. For `--sfx-csv` and
  `--music-csv`, use a header `file,start,volume` and rows like
  `tone.wav,1.5,0.4`. Paths are relative to the CSV. Sounds mix into the
  first track at the given seconds and linear gain.
- `--watermark logo.png` adds a bottom-right image. `--subtitles captions.srt`
  burns in captions.
- `-o DIR` defaults to the input folder. Existing paths are refused. Use a
  fresh directory to repeat an export. Publication requires hard links.
  `--parallel N` runs up to N exports together (default 2). `--dry-run`
  probes the input and prints the commands without writing files.
  `--keep-temp` retains the staging folder.

## Compatibility and tests

The Max and Ultra Python scripts, Bash and PowerShell forward to the same
tool. Bash keeps `-c`, `-p`, `--output` and the three-format `--all`.
PowerShell accepts `.\VideoMagic.ps1 -InputFile clip.mp4 -YouTube -NoOpen`.
Its `auto` encoder uses CPU. The old unused `-OverlaysCsv` now reports an error.

Run `python3 -m unittest discover -s tests -v` with Bash installed. Tests
generate temporary clips, encode on CPU and inspect the outputs with
ffprobe. The PowerShell smoke test runs when `pwsh` is available.
