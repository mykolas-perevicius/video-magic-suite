# VideoMagic

Export H.264 MP4s from a local video with Python 3.9+ and FFmpeg (including
ffprobe, libx264 and AAC) on your PATH. Use an FFmpeg build with libass for
subtitles, minterpolate for motion interpolation and zscale + tonemap for
HDR. For preview and tests install Pillow with
`python3 -m pip install "Pillow>=10.1"`.

## Open the local editor

```sh
python3 studio.py
```

Open the full address printed in the terminal. It includes a fresh access
key. Keep it private. The server binds only to 127.0.0.1. The page uses
local assets and makes no requests to outside services. Press Ctrl+C to
stop the server and remove temporary uploads. Keep enough disk space for
a local copy of each clip and its exports.

Drop clips or a folder, scrub the frame and drag the horizontal focus.
Choose **Set point** to start a path, then scrub and drag again. The five
thumbnails show framing. Click to toggle sizes. Trim, focus points, captions and cuts stay
with each clip. Format, speed and size settings apply to the queue. Saved presets come from `~/.videomagic`.
Progress uses FFmpeg timestamps. Cancel stops the active encode and the
rest of the queue. Completed clips remain in new subfolders of `exports/`
(or start with `-o DIR`). Refresh to start a fresh queue.

## Tighten

Choose **Find long silences** on a clip. VideoMagic looks for at least a
second below −38 dB on every playable source track. It leaves about 150 ms
at each edge and rounds to video frames. **Preview join** shows the frames
on either side and plays up to a second of audio from each side on the first
playable track. Only **Accept cut** adds a cut to the export. You can undo
it before exporting. Changing the trim, frame rate or preset clears proposals.

```sh
python3 video-magic.py clip.mp4 --tighten
python3 video-magic.py clip.mp4 --cut 1.15 2.45 --cut 3.75 5.05 --captions words.vtt --youtube
```

The first command lists suggestions without creating a video. Copy only
the ranges you want into the second command. Times refer to the original
trimmed timeline, even for later cuts. Both caption modes follow the edits.
A cue entirely inside a cut disappears. The source is never modified.

## Captions and posting checks

```sh
python3 video-magic.py clip.mp4 --tiktok --focus-at 0 25 --focus-at 4 80 --captions words.vtt --caption-mode track --check
```

- Focus times are seconds from the start of the trim. Values represent
  horizontal crop travel in percent, interpolated between points.
- Supply plain UTF-8 SRT or VTT timed to the trimmed clip. No transcription
  runs. `--captions` (also `--subtitles`) burns text by default. `track`
  embeds switchable MP4 timed text. Both use format-specific inset areas.
  Players can override track placement and sites may drop the track.
  Styling is discarded and long cues are split into two-line pages.
- `--check` inspects finished files. It checks duration and bytes, samples
  up to 30 seconds for black bars and measures first-track loudness.
  [platforms.json](platforms.json) records the upload routes, dates and
  sources. Unconfirmed limits are marked. Inset areas, bar detection and
  loudness are editing guidance. Upload rules can vary by account and app.

## From one recording to five posts

```sh
python3 video-magic.py clip.mp4 --preview --all-formats --focus auto --crop 0 --save-preset game
python3 video-magic.py clip.mp4 --use-preset game --trim 0:05 0:20 --max-size 25MB
python3 video-magic.py footage/ --use-preset game -o posts/
```

- `--preview` writes one small PNG showing a frame near the midpoint in
  each chosen format (all five by default). Check it before exporting.
- `--focus left|centre|right` anchors horizontal framing after the edge
  crop. A percentage like `70%` sets the position between the leftmost and
  rightmost crops. Use `--crop 0` for subjects close to an edge.
  `auto` samples motion six times per second, filters spikes, ignores tiny
  changes and limits pan speed. It warns and holds the last position or
  centres when unsure. Camera pans and multiple movers can confuse it.
- `--trim START END` uses seconds or timestamps. END is an absolute time.
  Added sounds and captions use the trimmed timeline. `--max-size 25MB`
  caps **each file** at less than 25,000,000 bytes. Use MB, MiB, KB or B.
  Lossy x264 runs two passes, retries oversize files at lower bitrates and
  fails without publishing if the limit is too small.
- Presets are new JSON files in `~/.videomagic` or `--settings-dir DIR`.
  They store formats, framing, quality, FPS and limits. Clip paths, assets
  and trims stay local to one run. Command-line values override saved
  numbers and format flags add to the selection.
- Pass a folder to process its top-level video files in order. Each gets
  its own subfolder in `exports/` or `-o DIR`. Keep the hidden completion
  receipts for safe reruns. Matching jobs skip, conflicts and broken clips
  count as failures, and the final summary returns nonzero on any failure.
- Tagged PQ and HLG clips are tone-mapped to limited-range BT.709 SDR.
  Variable frame timing is converted using presentation timestamps to
  keep playback aligned with audio.

## Formats and options

```sh
python3 video-magic.py "my clip.mp4" --youtube --tiktok -o exports
python3 video-magic.py clip.mp4 --all-formats --crop 0 --fps 30 --preset fast
python3 video-magic.py clip.mp4 --ultra --quality excellent
python3 video-magic.py clip.mp4 --max --no-gpu
python3 video-magic.py --help
```

With no format selected, you get a 1080-pixel-high `clip_ENHANCED.mp4` at
the cropped display ratio. Max and Ultra default to YouTube. Combine flags
or use `--all-formats` for all five crops with square pixels.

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
- Decodable audio tracks stay separate and are loudness-normalized to 48 kHz AAC.
  FFmpeg probes the first audio frame per track and reports skipped tracks.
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
GitHub Actions requires it on Linux, macOS and Windows and also drives the
page in Chromium, WebKit and Firefox. To repeat the browser checks, install
`playwright==1.62.0`, run `python3 -m playwright install --with-deps`, then
`python3 tests/browser_flow.py`. Each browser test compares its MP4 with
a CLI export using SHA-256 on the same machine.
