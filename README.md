# Melody in Frame: Show Your SYMPHONY Prelude Notes

[![Melody in Frame](https://make.fun/badge/u-akun-cuan-melody-in-frame-show-your-symphony-de85daa2.svg)](https://make.fun/)
[![Rank](https://make.fun/badge/u-akun-cuan-melody-in-frame-show-your-symphony-de85daa2/unclejo119-lab/melody-in-frame-entry/rank.svg)](https://make.fun/)
[![Reward](https://make.fun/badge/u-akun-cuan-melody-in-frame-show-your-symphony-de85daa2/unclejo119-lab/melody-in-frame-entry/reward.svg)](https://make.fun/)

Entry for the make.fun bounty
[Melody in Frame: Show Your SYMPHONY Prelude Notes](https://make.fun/)
(`u-akun-cuan-melody-in-frame-show-your-symphony-de85daa2`).

## What it does

`main.py` (Python 3.13, standard library only, no network) renders one
carefully framed image of the entrant's **Your Melody** section — the
eight-note Prelude melody with its **Melody No.** — and writes it to
`/output/entry.png` (1024×1024 PNG, well under the 1 MiB gate).

The image is drawn entirely in code: a framed certificate-style card with
the SYMPHONY Prelude header, a navy **MELODY No. 0007** badge, and a white
staff card holding a treble clef, 4/4 time, the eight notes
(C5 · E5 · G5 · A5 · G5 · E5 · D5 · C5) with their names labelled, and the
sequence spelled out again as a caption — so the melody and the Pass number
stay legible at a glance, with nothing cropped, blurred, or glared away.

## Run

```sh
python3 main.py            # writes /output/entry.png
OUTPUT_DIR=/tmp/out python3 main.py
```

Two runs produce byte-identical output. The program creates `/output`
if needed and clears only its contents (never the directory itself),
so it also passes a grader sandbox where the parent is read-only.

## Files

- `main.py` — the renderer (canvas rasterizer, text engine, PNG encoder)
- `font_data.py` — baked glyph bitmaps (DejaVu Sans Bold + Noto Music
  treble clef, rendered once at build time; no font files needed at grade
  time)
- `LICENSE` — MIT

## License

MIT — see [LICENSE](LICENSE).
