"""
Abstract connecting dots image generator.
Generates a transparent-capable image with dots of varying sizes
connected by gradient lines, creating a 3D neural-network-like effect.
"""

import random
import math
import argparse
import sys
import os
import multiprocessing
import tempfile
from PIL import Image, ImageDraw


# ---------------------------------------------------------------------------
# Configuration defaults
# ---------------------------------------------------------------------------
DEFAULT_WIDTH = 3840
DEFAULT_HEIGHT = 2160
DEFAULT_NUM_DOTS = 200
DEFAULT_MIN_RADIUS = 5
DEFAULT_MAX_RADIUS = 30
DEFAULT_CONNECT_DISTANCE = None  # auto: ~17.6% of the shorter image dimension
                                 # pass an explicit px value to override
DEFAULT_CLUSTER_SIGMA = 0.22     # spread of the central cluster as fraction of image size
DEFAULT_MIN_DOT_SPACING = 40    # minimum edge-to-edge gap between any two dots (px)
DEFAULT_SUPERSAMPLE = 3         # render at this multiple then downscale (SSAA)
DEFAULT_BACKGROUND = "transparent"  # canvas fill: "transparent", "white", "#rrggbb", …
DEFAULT_OUTPUT = "output.png"

# Color mapping: small dots → gray, large dots → black
MIN_GRAY = 160   # channel value for the smallest dot  (light gray)
MAX_GRAY = 10    # channel value for the largest dot   (near black)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def radius_to_gray(radius: float, min_r: float, max_r: float) -> int:
    """Map a dot radius to a grayscale channel value (0 = black, 255 = white)."""
    if max_r == min_r:
        return MAX_GRAY
    t = (radius - min_r) / (max_r - min_r)   # 0 → smallest, 1 → largest
    return round(MIN_GRAY + t * (MAX_GRAY - MIN_GRAY))


def lerp_color(c1: tuple, c2: tuple, t: float) -> tuple:
    """Linearly interpolate between two RGBA tuples."""
    return tuple(round(c1[i] + (c2[i] - c1[i]) * t) for i in range(4))


def _lines_worker(args: tuple) -> str:
    """
    Multiprocessing worker: renders a batch of gradient line specs onto a blank
    RGBA overlay, saves it to a temp file, and returns the file path.
    Writing to disk avoids sending hundreds of MB through the IPC queue.
    """
    width, height, line_specs = args
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for x0, y0, x1, y1, c0, c1, thick in line_specs:
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length == 0:
            continue
        steps = max(1, min(int(length), 400))
        inv = 1.0 / steps
        for i in range(steps):
            color = lerp_color(c0, c1, (i + 0.5) * inv)
            draw.line(
                [(x0 + dx * i * inv,       y0 + dy * i * inv),
                 (x0 + dx * (i + 1) * inv, y0 + dy * (i + 1) * inv)],
                fill=color, width=thick,
            )
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    # compress_level=1 keeps saving fast; PNG is still lossless
    overlay.save(path, "PNG", compress_level=1)
    return path


# ---------------------------------------------------------------------------
# Main generation
# ---------------------------------------------------------------------------

def generate(
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    num_dots: int = DEFAULT_NUM_DOTS,
    min_radius: int = DEFAULT_MIN_RADIUS,
    max_radius: int = DEFAULT_MAX_RADIUS,
    connect_distance: float | None = DEFAULT_CONNECT_DISTANCE,
    cluster_sigma: float = DEFAULT_CLUSTER_SIGMA,
    min_dot_spacing: float = DEFAULT_MIN_DOT_SPACING,
    supersample: int = DEFAULT_SUPERSAMPLE,
    background: str = DEFAULT_BACKGROUND,
    seed: int | None = None,
    output: str = DEFAULT_OUTPUT,
):
    rng = random.Random(seed)
    s = max(1, supersample)   # internal scale factor

    # Auto-scale connect_distance to ~17.6 % of the shorter output dimension
    # (equivalent to 380 px on the default 3840×2160 canvas).
    if connect_distance is None:
        connect_distance = round(min(width, height) * 0.176)

    # All pixel-space values are worked in render (scaled) coordinates
    rw, rh = width * s, height * s
    r_connect   = connect_distance * s
    r_min_gap   = min_dot_spacing  * s
    r_min_r     = min_radius       * s
    r_max_r     = max_radius       * s

    def progress(step: str, current: int, total: int) -> None:
        pct = current / total
        bar_len = 40
        filled = round(bar_len * pct)
        bar = "#" * filled + "-" * (bar_len - filled)
        sys.stdout.write(f"\r  {step:<16} [{bar}] {current}/{total}")
        sys.stdout.flush()
        if current == total:
            sys.stdout.write("\n")

    # ---- place dots using Gaussian distribution centred on the image -------
    # sigma is expressed as a fraction of the smaller image dimension so the
    # cluster looks the same regardless of aspect ratio.
    sigma = cluster_sigma * min(rw, rh)
    cx, cy = rw / 2, rh / 2

    print(f"Canvas: {width}×{height}  (render: {rw}×{rh}, {s}× SSAA)  |"
          f"  dots: {num_dots}  |  connect: {connect_distance}px  |  gap: {min_dot_spacing}px")

    # -- placing dots --------------------------------------------------------
    print("Placing dots...")
    dots = []
    max_attempts = num_dots * 500   # give up after this many rejections total
    attempts = 0
    while len(dots) < num_dots and attempts < max_attempts:
        attempts += 1
        r = rng.uniform(r_min_r, r_max_r)
        x = rng.gauss(cx, sigma)
        y = rng.gauss(cy, sigma)
        # Reject dots outside the canvas
        if x - r < 0 or x + r > rw or y - r < 0 or y + r > rh:
            continue
        # Reject dots that overlap or are too close to an already-placed dot
        if any(math.hypot(x - d["x"], y - d["y"]) < r + d["r"] + r_min_gap for d in dots):
            continue
        gray = radius_to_gray(r, r_min_r, r_max_r)
        alpha = round(120 + 135 * (r - r_min_r) / max(r_max_r - r_min_r, 1))
        dots.append({"x": x, "y": y, "r": r, "gray": gray, "alpha": alpha})
        progress("placing dots", len(dots), num_dots)
    if len(dots) < num_dots:
        print(f"  Warning: only placed {len(dots)}/{num_dots} dots before hitting attempt limit."
              " Try reducing --min-dot-spacing or --num-dots.")

    # ---- create image ------------------------------------------------------
    print("Creating canvas...")
    bg_color = (0, 0, 0, 0) if background.lower() == "transparent" else background
    img = Image.new("RGBA", (rw, rh), bg_color)

    # ---- collect line specs ------------------------------------------------
    total_pairs = len(dots) * (len(dots) - 1) // 2
    print(f"Collecting lines ({total_pairs} pairs)...")
    line_specs = []
    pairs_done = 0
    report_every = max(1, total_pairs // 200)
    for i in range(len(dots)):
        for j in range(i + 1, len(dots)):
            pairs_done += 1
            a, b = dots[i], dots[j]
            dist = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            if dist <= r_connect:
                proximity = 1.0 - dist / r_connect   # 1 = adjacent, 0 = at max distance
                color_a = (a["gray"], a["gray"], a["gray"], round(a["alpha"] * proximity * 0.85))
                color_b = (b["gray"], b["gray"], b["gray"], round(b["alpha"] * proximity * 0.85))
                thickness = max(s, round(proximity * (a["r"] + b["r"]) * 0.12))
                line_specs.append((a["x"], a["y"], b["x"], b["y"], color_a, color_b, thickness))
            if pairs_done % report_every == 0 or pairs_done == total_pairs:
                progress("collecting", pairs_done, total_pairs)

    # ---- draw lines in parallel --------------------------------------------
    num_workers = max(1, os.cpu_count() or 4)
    chunk_size = max(1, math.ceil(len(line_specs) / num_workers) if line_specs else 1)
    chunks = [line_specs[k: k + chunk_size] for k in range(0, len(line_specs), chunk_size)]
    n_chunks = len(chunks)
    print(f"Drawing {len(line_specs)} lines ({n_chunks} worker(s), ~{chunk_size} lines each)...")
    if line_specs:
        worker_args = [(rw, rh, chunk) for chunk in chunks]
        tmp_paths = []
        with multiprocessing.Pool(processes=n_chunks) as pool:
            for i, path in enumerate(pool.imap_unordered(_lines_worker, worker_args), 1):
                tmp_paths.append(path)
                progress("rendering", i, n_chunks)
        for i, path in enumerate(tmp_paths, 1):
            with Image.open(path) as overlay:
                img.alpha_composite(overlay)
            os.unlink(path)
            progress("compositing", i, n_chunks)
        del tmp_paths

    # ---- draw dots (on top of lines) ----------------------------------------
    print("Drawing dots...")
    draw = ImageDraw.Draw(img)
    for idx, d in enumerate(dots, 1):
        x, y, r = d["x"], d["y"], d["r"]
        g, al = d["gray"], d["alpha"]
        bbox = [x - r, y - r, x + r, y + r]
        draw.ellipse(bbox, fill=(g, g, g, al))
        progress("drawing dots", idx, num_dots)

    # ---- downsample to final resolution ------------------------------------
    if s > 1:
        print(f"Downsampling {rw}×{rh} → {width}×{height} (Lanczos)...")
        img = img.resize((width, height), Image.LANCZOS)

    # ---- save --------------------------------------------------------------
    print("Saving...")
    img.save(output, "PNG")
    print(f"Done → {output}  ({width}×{height})")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate an abstract connecting-dots (neural network) image."
    )
    parser.add_argument("-W", "--width",            type=int,   default=DEFAULT_WIDTH)
    parser.add_argument("-H", "--height",           type=int,   default=DEFAULT_HEIGHT)
    parser.add_argument("-n", "--num-dots",         type=int,   default=DEFAULT_NUM_DOTS)
    parser.add_argument("--min-radius",             type=int,   default=DEFAULT_MIN_RADIUS)
    parser.add_argument("--max-radius",             type=int,   default=DEFAULT_MAX_RADIUS)
    parser.add_argument("-d", "--connect-distance", type=float, default=None,
                        help="Max centre-to-centre distance (output px) to draw a line."
                             " Defaults to ~17.6%% of the shorter image dimension.")
    parser.add_argument("--cluster-sigma",          type=float, default=DEFAULT_CLUSTER_SIGMA,
                        help="Spread of the central cluster (fraction of image size, default 0.22)")
    parser.add_argument("--min-dot-spacing",        type=float, default=DEFAULT_MIN_DOT_SPACING,
                        help="Minimum edge-to-edge gap between dots in output pixels (default 40)")
    parser.add_argument("--supersample",             type=int,   default=DEFAULT_SUPERSAMPLE,
                        help="Internal render scale for anti-aliasing, then downscaled (default 3)")
    parser.add_argument("--background",              type=str,   default=DEFAULT_BACKGROUND,
                        help="Canvas background: 'transparent', 'white', '#rrggbb', etc. (default: transparent)")
    parser.add_argument("-s", "--seed",             type=int,   default=None,
                        help="Random seed for reproducibility")
    parser.add_argument("-o", "--output",           type=str,   default=DEFAULT_OUTPUT)

    args = parser.parse_args()
    generate(
        width=args.width,
        height=args.height,
        num_dots=args.num_dots,
        min_radius=args.min_radius,
        max_radius=args.max_radius,
        connect_distance=args.connect_distance,
        cluster_sigma=args.cluster_sigma,
        min_dot_spacing=args.min_dot_spacing,
        supersample=args.supersample,
        background=args.background,
        seed=args.seed,
        output=args.output,
    )
