"""Remove thin dark cracks from a PBR texture set (diffuse / roughness / normal).

Grey-scale morphological closing (dilate then erode) fills thin dark features
narrower than 2*RADIUS px; pixels where closing raised luminance by more than
THRESH are treated as crack and replaced in every map (normal -> flattened).
The result tiles like the original (wrap-around edges).

Run with Blender's Python (numpy):
  blender -b --factory-startup -P tools/remove_cracks.py -- <tex_dir> <tex_id> [radius] [thresh]
Writes <tex_id>_nocrack_{diff,rough,nor_gl}_2k.png next to the originals.
"""
import os
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
TEX_DIR, TEX_ID = args[0], args[1]
RADIUS = int(args[2]) if len(args) > 2 else 6
THRESH = float(args[3]) if len(args) > 3 else 0.035


def load(name, non_color):
    im = bpy.data.images.load(os.path.join(TEX_DIR, name))
    if non_color:
        im.colorspace_settings.name = "Non-Color"
    w, h = im.size
    a = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    return im, a


def shift_reduce(a, r, fn):
    """Separable square max/min filter with wrap-around (keeps tiling)."""
    out = a.copy()
    for axis in (0, 1):
        acc = out.copy()
        for d in range(1, r + 1):
            acc = fn(acc, np.roll(out, d, axis))
            acc = fn(acc, np.roll(out, -d, axis))
        out = acc
    return out


def blur(a, r):
    out = a.copy()
    for axis in (0, 1):
        acc = out.copy()
        for d in range(1, r + 1):
            acc += np.roll(out, d, axis) + np.roll(out, -d, axis)
        out = acc / (2 * r + 1)
    return out


def save(src_im, arr, name):
    h, w, _ = arr.shape
    im = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    im.colorspace_settings.name = src_im.colorspace_settings.name
    im.pixels = arr.ravel()
    im.filepath_raw = os.path.join(TEX_DIR, name)
    im.file_format = "PNG"
    im.save()
    print("wrote", im.filepath_raw)


d_im, diff = load(f"{TEX_ID}_diff_2k.jpg", False)
r_im, rough = load(f"{TEX_ID}_rough_2k.jpg", True)
n_im, nor = load(f"{TEX_ID}_nor_gl_2k.jpg", True)

lum = diff[..., :3].mean(2)
local = blur(blur(lum, 16), 16)                    # neighbourhood brightness
dark = (blur(lum, 1) < THRESH * local).astype(np.float32)   # THRESH ~0.6: much darker than surroundings
# keep only connected/elongated dark runs: isolated grain pores average out
dens = blur(dark, RADIUS)
crack = (dens > 0.12).astype(np.float32) * dark
crack = shift_reduce(crack, RADIUS, np.maximum)    # cover crack edges / shoulders
mask = np.clip(blur(crack, 3) * 1.4, 0, 1)
print(f"crack coverage: {float((mask > 0.5).mean()) * 100:.2f}% of pixels")

# fill by copying uncracked texture from shifted positions (keeps real grain),
# choose per pixel the candidate whose source is least cracked, match local tone
h, w = lum.shape
offsets = [(0, w // 3), (h // 2, w // 2), (h // 3, -w // 4), (-h // 4, w // 5)]
src_mask = np.stack([np.roll(mask, o, (0, 1)) for o in offsets])
best = np.argmin(src_mask, 0)


def pick(a):
    cands = np.stack([np.roll(a, o, (0, 1)) for o in offsets])
    return np.take_along_axis(cands, best[None, ..., None] if a.ndim == 3 else best[None], 0)[0]


# local tone measured WITHOUT the crack pixels, otherwise the fill inherits the crack's darkness
keep = 1.0 - mask
clean_local = blur(blur(lum * keep, 24), 24) / np.maximum(blur(blur(keep, 24), 24), 1e-3)
tone_fix = (clean_local / np.maximum(pick(clean_local), 1e-4))[..., None]
m3 = mask[..., None]
diff_out = diff.copy()
diff_out[..., :3] = diff[..., :3] * (1 - m3) + pick(diff[..., :3]) * tone_fix * m3
rough_out = rough.copy()
rough_out[..., :3] = rough[..., :3] * (1 - m3) + pick(rough[..., :3]) * m3
nor_out = nor.copy()
nor_out[..., :3] = nor[..., :3] * (1 - m3) + pick(nor[..., :3]) * m3
mask = m3

save(d_im, np.clip(diff_out, 0, 1), f"{TEX_ID}_nocrack_diff_2k.png")
save(r_im, np.clip(rough_out, 0, 1), f"{TEX_ID}_nocrack_rough_2k.png")
save(n_im, np.clip(nor_out, 0, 1), f"{TEX_ID}_nocrack_nor_gl_2k.png")
mimg = np.repeat(mask, 3, 2)
save(r_im, np.concatenate([mimg, np.ones_like(mask)], 2), f"{TEX_ID}_crackmask_2k.png")
