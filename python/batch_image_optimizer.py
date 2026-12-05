#!/usr/bin/env python3
"""AMIIC Batch Image Optimizer (Python version). Needs Pillow: pip install Pillow"""
import os
import shutil
import sys

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.stderr.write("Error: Pillow is not installed. Run: pip install Pillow\n")
    sys.exit(2)

EXTS = ("jpg", "jpeg", "png", "webp")
MAX_PIXELS = 100000000
Image.MAX_IMAGE_PIXELS = None  # we apply our own limit above


def usage():
    return (
        "Usage: batch_image_optimizer.py -i INPUT_DIR -o OUTPUT_DIR [options]\n"
        "  -i, --input DIR     folder with images (jpg, jpeg, png, webp)\n"
        "  -o, --output DIR    folder for the results (must be outside the input folder)\n"
        "  --max-width N       fit inside this width, never enlarge (default 1600)\n"
        "  --max-height N      fit inside this height, never enlarge (default 1600)\n"
        "  --quality N         1-100 for jpg and webp (default 82)\n"
        "  --recursive         include sub-folders\n"
        "  --overwrite         replace files that already exist in the output folder\n"
        "  --dry-run           show the plan, write nothing\n"
    )


def is_num(s, lo, hi):
    return s.isascii() and s.isdigit() and lo <= int(s) <= hi


def parse(argv):
    o = {"in": None, "out": None, "mw": 1600, "mh": 1600, "q": 82, "rec": False, "ow": False, "dry": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-i", "--input", "-o", "--output", "--max-width", "--max-height", "--quality"):
            i += 1
            if i >= len(argv):
                return None
            v = argv[i]
            if a in ("-i", "--input"):
                o["in"] = v
            elif a in ("-o", "--output"):
                o["out"] = v
            else:
                lim = (1, 100) if a == "--quality" else (1, 100000)
                if not is_num(v, *lim):
                    return None
                o[{"--max-width": "mw", "--max-height": "mh", "--quality": "q"}[a]] = int(v)
        elif a == "--recursive":
            o["rec"] = True
        elif a == "--overwrite":
            o["ow"] = True
        elif a == "--dry-run":
            o["dry"] = True
        else:
            return None
        i += 1
    if not o["in"] or not o["out"]:
        return None
    return o


def fit(w, h, mw, mh):
    """Integer maths so every version rounds the same way."""
    if w <= mw and h <= mh:
        return w, h
    if w * mh > h * mw:
        nw = mw
        nh = (h * mw * 2 + w) // (2 * w)
    else:
        nh = mh
        nw = (w * mh * 2 + h) // (2 * h)
    return max(1, nw), max(1, nh)


def pct(a, b):
    """Percent change from a to b, truncated toward zero, as +N% / -N%."""
    n = (b - a) * 100
    q = abs(n) // a
    if n < 0:
        q = -q
    return "%+d%%" % q


def is_apng(path):
    with open(path, "rb") as f:
        return b"\x00\x00\x00\x08acTL" in f.read()


def collect(root, recursive):
    out = []
    if recursive:
        for r, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(r, d))]
            for f in files:
                p = os.path.join(r, f)
                if not f.startswith(".") and not os.path.islink(p):
                    out.append(os.path.relpath(p, root).replace(os.sep, "/"))
    else:
        for f in os.listdir(root):
            p = os.path.join(root, f)
            if not f.startswith(".") and os.path.isfile(p) and not os.path.islink(p):
                out.append(f)
    out.sort(key=lambda s: s.encode("utf-8", "surrogateescape"))
    return out


def optimize(src, dst, ext, nw, nh, resized, q, im):
    icc = im.info.get("icc_profile")
    if resized:
        if im.mode == "P":
            im = im.convert("RGBA" if "transparency" in im.info else "RGB")
        im = im.resize((nw, nh), Image.LANCZOS)
    if ext in ("jpg", "jpeg"):
        kw = {"quality": q, "optimize": True, "progressive": True}
        if im.mode in ("RGB", "RGBA"):
            kw["subsampling"] = 2
        if im.mode == "RGBA":
            im = im.convert("RGB")
        if icc:
            kw["icc_profile"] = icc
        im.save(dst, "JPEG", **kw)
    elif ext == "png":
        kw = {"optimize": True, "compress_level": 9}
        if icc:
            kw["icc_profile"] = icc
        im.save(dst, "PNG", **kw)
    else:
        kw = {"quality": q, "method": 6}
        if icc:
            kw["icc_profile"] = icc
        im.save(dst, "WEBP", **kw)


def main(argv):
    o = parse(argv)
    if o is None:
        sys.stderr.write(usage())
        return 2
    if not os.path.isdir(o["in"]):
        sys.stderr.write("Error: Input folder not found: %s\n" % o["in"])
        return 2
    rin = os.path.realpath(o["in"])
    rout = os.path.realpath(o["out"])
    if rout == rin or rout.startswith(rin + os.sep):
        sys.stderr.write("Error: The output folder must be outside the input folder.\n")
        return 2
    n_ok = n_same = n_skip = n_fail = 0
    tin = tout = 0
    lines = []
    for rel in collect(o["in"], o["rec"]):
        src = os.path.join(o["in"], rel)
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
        if ext not in EXTS:
            lines.append("SKIP  %s  (not a supported image)" % rel)
            n_skip += 1
            continue
        dst = os.path.join(o["out"], rel)
        if os.path.lexists(dst) and not o["ow"]:
            lines.append("SKIP  %s  (output exists, use --overwrite)" % rel)
            n_skip += 1
            continue
        size_in = os.path.getsize(src)
        try:
            if ext == "png" and is_apng(src):
                lines.append("SKIP  %s  (animated)" % rel)
                n_skip += 1
                continue
            with Image.open(src) as im0:
                if ext == "webp" and getattr(im0, "n_frames", 1) > 1:
                    lines.append("SKIP  %s  (animated)" % rel)
                    n_skip += 1
                    continue
                w0, h0 = im0.size
                if w0 * h0 > MAX_PIXELS:
                    raise ValueError("too large")
                im0.load()
                im = ImageOps.exif_transpose(im0)
                im.load()
                w, h = im.size
                nw, nh = fit(w, h, o["mw"], o["mh"])
                resized = (nw, nh) != (w, h)
                if o["dry"]:
                    lines.append("PLAN  %s  %dx%d -> %dx%d  %d bytes" % (rel, w, h, nw, nh, size_in))
                    n_ok += 1
                    tin += size_in
                    continue
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
                tmp = dst + ".tmp-amiic"
                try:
                    optimize(src, tmp, ext, nw, nh, resized, o["q"], im)
                    size_out = os.path.getsize(tmp)
                    if not resized and size_out >= size_in:
                        os.remove(tmp)
                        shutil.copyfile(src, dst)
                        lines.append("SAME  %s  %dx%d  %d bytes (kept original, not smaller)" % (rel, w, h, size_in))
                        n_same += 1
                        tin += size_in
                        tout += size_in
                    else:
                        os.replace(tmp, dst)
                        lines.append("OK    %s  %dx%d -> %dx%d  %d -> %d bytes (%s)" % (
                            rel, w, h, nw, nh, size_in, size_out, pct(size_in, size_out)))
                        n_ok += 1
                        tin += size_in
                        tout += size_out
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
        except Exception:
            lines.append("FAIL  %s  (cannot read or write this image)" % rel)
            n_fail += 1
    if o["dry"]:
        lines.append("Plan: %d image%s to process, %d skipped, %d failed." % (n_ok, "" if n_ok == 1 else "s", n_skip, n_fail))
    else:
        s = "Done: %d image%s, %d optimized, %d kept as is, %d skipped, %d failed." % (
            n_ok + n_same + n_fail, "" if n_ok + n_same + n_fail == 1 else "s", n_ok, n_same, n_skip, n_fail)
        if tin:
            s += " %d -> %d bytes (%s)." % (tin, tout, pct(tin, tout))
        lines.append(s)
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8", "surrogateescape"))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
