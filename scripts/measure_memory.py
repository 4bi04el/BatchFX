"""Controlled synthetic RSS probe; run each case in a fresh Linux process."""
import argparse
import json
import resource

from PIL import Image

from batchfx.processing import (
    align_motion_results, apply_drop_shadow_expanded, motion_blur_expanded,
    prepare_type_a, render_type_a,
)

parser = argparse.ArgumentParser()
parser.add_argument("kind", choices=("a", "b"))
parser.add_argument("width", type=int, choices=(640, 1200))
args = parser.parse_args()
size = (args.width, 480 if args.width == 640 else 800)
baseline = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
source = Image.new("RGBA", size, (180, 70, 30, 192))
if args.kind == "a":
    cache = prepare_type_a(source)
    results = render_type_a(cache)
    persistent_bytes = size[0] * size[1] * 4 + sum(a.nbytes for a in cache.values())
    persistent_bytes += sum(im.width * im.height * 4 for im in results.values())
else:
    cache, raw = [], []
    for distance in (10, 15):
        blurred = motion_blur_expanded(source, distance)
        cache.append(blurred)
        raw.append(apply_drop_shadow_expanded(*blurred))
    results, bounds = align_motion_results(size, raw)
    persistent_bytes = size[0] * size[1] * 4
    persistent_bytes += sum(im.width * im.height * 4 for im, _ in cache + raw)
    persistent_bytes += sum(im.width * im.height * 4 for im in results)
print(json.dumps(dict(kind=args.kind, size=size, baseline_rss_kib=baseline,
                     peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                     persistent_pixel_bytes=persistent_bytes)))
