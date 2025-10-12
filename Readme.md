# Interview Helper (Capture-Cue)

Interview Helper(Capture-Cue) is a lightweight, always‑on‑top overlay that helps you quickly capture what’s on your screen, get instant AI insights, and keep track of your recent interactions. It stays fully click‑through and never steals focus, so it doesn’t get in your way while you work or present.

## What it does

- Overlay for AI responses
  - Clean, distraction‑free overlay that shows AI answers to your captures or audio.
  - Non‑interactive: mouse clicks pass through to the apps beneath; it never activates.
  - Expand to a near‑full screen view for long replies.
- Fast screen capture → AI analysis
  - Snap the current screen and send it to the AI for analysis.
  - Responses are saved to history so you can revisit them quickly.
- Audio assist (default speaker)
  - One‑tap Listen mode to capture system audio (speaker/loopback) by default.
  - Switch between Speaker and Mic via hotkeys.
  - Transcribe + analyze audio and append partial streaming updates live.
- History at a glance
  - Recent captures/analyses listed in the overlay.
  - Load the last 10 with quick hotkeys.
- Presentation‑safe
  - Overlay is click‑through and non‑activating.
  - Optional privacy mode to exclude the overlay from screen sharing/capture on supported Windows builds.
- System tray control
  - Tray menu for toggle overlay, capture, listen, privacy toggle, and quit.

## Keyboard shortcuts

All shortcuts use a two‑stage combo starting with Shift+Z. Hold Shift and press Z, then press the final key.

- Core
  - Shift+Z+X — Show/Hide overlay
  - Shift+Z+C — Capture/Search (analyze current screen)
  - Shift+Z+L — Listen on/off
  - Shift+Z+T — Close application
- Editing / Sources
  - Shift+Z+A — Copy response to clipboard
  - Shift+Z+G — Clear response
  - Shift+Z+R — Select Speaker source
  - Shift+Z+M — Select Mic source
- Move overlay
  - Shift+Z+Up/Down/Left/Right — Nudge overlay (doesn’t grab focus)
- History (first 10)
  - Shift+Z+0..9 — Load history item 1..10
- View / Reading
  - Shift+Z+F — Expand/Restore the response area
  - Shift+Z+W — Scroll up (small step)
  - Shift+Z+S — Scroll down (small step)

Notes:
- The overlay is fully mouse‑transparent, so all interaction is via keyboard or tray.
- Numeric keys work from top row or numpad (0..9). Shifted symbols like ) ! @ # are normalized to digits.

## System tray

- Show/Hide Overlay (with shortcut shown)
- Capture Screen (with shortcut shown)
- Listen on/off
- Hide overlay in screen share (privacy)
- Quit

## Privacy and focus behavior

- Non‑activating window: the overlay never steals focus.
- Click‑through: mouse events pass through to underlying apps.
- Optional Windows privacy mode uses SetWindowDisplayAffinity to exclude the overlay from screen sharing/capture (when supported by OS/GPU session).

## Requirements

- Windows
- Python 3.11+
- PyQt5, pynput, PyAudio (for audio features), numpy, PIL, google generative AI client
- See `requirements.txt` for the full list; `build.py` packages everything into a single EXE.

## Build

Use the helper script to package a single executable.

```powershell
python .\build.py
```

Output appears in the `dist` folder.

## Tips

- Long responses: Use Expand (Shift+Z+F) and scroll (Shift+Z+W/S) to read comfortably.
- Default audio source is Speaker (loopback). Use R/M to switch.
- Screen capture hides the overlay while capturing, then restores it afterwards.

## Troubleshooting

- If the tray icon looks missing, ensure `icon.ico` is present or rebuild with the icon included.
- If PyAudio complains about missing DLLs, install it via pip compatible with your Python version and device architecture, or rebuild the EXE (the build script can collect PyAudio binaries).
- On some systems, privacy exclude may not activate due to GPU/OS constraints; it’s safe to leave it enabled, but behavior can vary.
