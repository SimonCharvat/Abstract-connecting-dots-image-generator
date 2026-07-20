# Abstract Connecting Dots Image Generator

Generates a transparent-background PNG of abstract nodes connected by gradient
lines — similar to how a neural network or force-directed graph is often
visualised.  Dots vary in size and shade (small = light gray, large = near
black), and connecting lines inherit the colours of the two endpoints, creating
a subtle depth illusion.

## Example

![Example output](example.jpg)

Generated with all default parameters and a fixed seed for reproducibility:

```
python generate.py -W 3840 -H 2160 -n 200 --min-radius 5 --max-radius 30 --cluster-sigma 0.22 --min-dot-spacing 40 --supersample 3 --background transparent --seed 42 -o output.png
```

> **Note:** The script outputs a PNG with a transparent background. The example above is a JPEG
> (flattened onto white) purely for smaller file size when presenting on the web.

---

## Requirements

Python 3.11+ and [Pillow](https://pillow.readthedocs.io/):

```bash
pip install -r requirements.txt
```

---

## Usage

```bash
python generate.py [options]
```

All parameters are optional — running the script with no arguments produces a
4 K transparent-background image at `output.png`.

### Parameters

| Flag | Default | Description |
|---|---|---|
| `-W` / `--width` | `3840` | Output image width in pixels |
| `-H` / `--height` | `2160` | Output image height in pixels |
| `-n` / `--num-dots` | `200` | Number of dots to place |
| `--min-radius` | `5` | Smallest dot radius in output pixels |
| `--max-radius` | `30` | Largest dot radius in output pixels |
| `-d` / `--connect-distance` | auto | Maximum centre-to-centre distance (output px) at which two dots are connected by a line. Defaults to ~17.6 % of the shorter image dimension (≈ 380 px at 4 K) |
| `--cluster-sigma` | `0.22` | Controls how tightly dots cluster around the centre. Expressed as a fraction of the shorter image dimension — smaller = tighter cluster |
| `--min-dot-spacing` | `40` | Minimum edge-to-edge gap between any two dots in output pixels. Prevents overlapping and hotspots |
| `--supersample` | `3` | Internal render scale for anti-aliasing. The scene is rendered at `supersample×` the target resolution and then downscaled with Lanczos. Use `1` to disable |
| `--background` | `transparent` | Canvas fill colour before anything is drawn. Accepts `transparent`, named colours (`white`, `black`, …) and hex codes (`#1a1a2e`) |
| `-s` / `--seed` | *(random)* | Integer seed for reproducible output |
| `-o` / `--output` | `output.png` | Output file path |

### Colour logic

| Element | Colour |
|---|---|
| **Small dots** | Light gray (`RGB 160, 160, 160`) |
| **Large dots** | Near-black (`RGB 10, 10, 10`) |
| **In-between dots** | Linearly interpolated between the two |
| **Connecting lines** | Gradient between the two endpoint colours |
| **Line opacity** | Fades proportionally with distance — lines near the connect-distance threshold are almost invisible |
| **Line thickness** | Scales with proximity and the average radius of the two endpoints |

---

## Tips

- **Tighter / looser network** — adjust `--cluster-sigma`. Default `0.22` gives one
  large connected cloud. Values above `0.35` start producing scattered islands.
- **More connections** — increase `--connect-distance` or add more dots with `-n`.
- **Dark background** — pass `--background black` or `--background "#0d0d1a"`.
- **Reproducibility** — always supply `-s`/`--seed` to get the same layout.
- **Speed vs. quality** — `--supersample 1` skips SSAA and is much faster; `--supersample 3` (default) gives smooth edges at the cost of ~9× more render pixels.

