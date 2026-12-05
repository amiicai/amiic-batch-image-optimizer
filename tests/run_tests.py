#!/usr/bin/env python3
"""Tests for the Python and Bash versions.
Run: python3 tests/run_tests.py   (needs python3 + Pillow, bash, ImageMagick)
"""
import hashlib, io, math, os, random, re, shutil, subprocess, sys, tempfile, unittest
from fractions import Fraction

from PIL import Image, ImageCms, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "python"))
import batch_image_optimizer as bio  # noqa: E402

PY = [sys.executable, os.path.join(ROOT, "python", "batch_image_optimizer.py")]
SH = ["bash", os.path.join(ROOT, "bash", "batch-image-optimizer.sh")]
IMPLS = {"python": PY, "bash": SH}


def run(cmd, *a):
    p = subprocess.run(cmd + list(a), capture_output=True)
    return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")


def noisy(w, h, seed=1):
    r = random.Random(seed)
    im = Image.new("RGB", (w, h))
    im.putdata([(int(255 * x / w), int(255 * y / h), r.randint(0, 255)) for y in range(h) for x in range(w)])
    return im


def tree_hash(d):
    h = hashlib.sha256()
    for r, ds, fs in sorted(os.walk(d)):
        for f in sorted(fs):
            p = os.path.join(r, f)
            h.update(p.encode()); h.update(open(p, "rb").read())
    return h.hexdigest()


def psnr(a, b):
    a = a.convert("RGB"); b = b.convert("RGB")
    assert a.size == b.size
    pa, pb = a.tobytes(), b.tobytes()
    mse = sum((x - y) ** 2 for x, y in zip(pa, pb)) / len(pa)
    return 99.0 if mse == 0 else 10 * math.log10(255 * 255 / mse)


def make_input(d):
    os.makedirs(os.path.join(d, "sub"))
    big = noisy(1200, 800)
    big.save(os.path.join(d, "photo.jpg"), quality=98)
    big.save(os.path.join(d, "photo2.JPEG"), quality=95)
    a = Image.new("RGBA", (900, 500), (0, 0, 0, 0))
    ImageDraw.Draw(a).ellipse((50, 50, 850, 450), fill=(255, 0, 0, 200))
    a.save(os.path.join(d, "alpha.png"))
    big.save(os.path.join(d, "pic.webp"), quality=95)
    pal = Image.new("P", (300, 200)); pal.putpalette([i // 3 * 5 % 256 for i in range(768)])
    ImageDraw.Draw(pal).rectangle((20, 20, 200, 120), fill=7); pal.save(os.path.join(d, "palette.png"))
    open(os.path.join(d, "notes.txt"), "w").write("x")
    open(os.path.join(d, "bad.jpg"), "wb").write(os.urandom(500))
    open(os.path.join(d, ".hidden.jpg"), "wb").write(b"x")
    fr = [Image.new("P", (50, 50), i * 20) for i in range(3)]
    fr[0].save(os.path.join(d, "anim.gif"), save_all=True, append_images=fr[1:])
    fr = [Image.new("RGB", (60, 60), (i * 40, 0, 0)) for i in range(3)]
    fr[0].save(os.path.join(d, "anim.webp"), save_all=True, append_images=fr[1:], duration=100)
    fr = [Image.new("RGBA", (60, 60), (i * 40, 0, 0, 255)) for i in range(3)]
    fr[0].save(os.path.join(d, "anim.png"), save_all=True, append_images=fr[1:], duration=100)
    ex = Image.Exif(); ex[0x0112] = 6; ex[0x010F] = "CameraCo"; ex[0x8825] = {1: "N", 2: (13.0, 45.0, 0.0)}
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    noisy(600, 300, 2).save(os.path.join(d, "rot.jpg"), quality=95, exif=ex, icc_profile=icc)
    noisy(2000, 500, 3).save(os.path.join(d, "sub", "wide.jpg"), quality=90)
    noisy(500, 2400, 4).save(os.path.join(d, "sub", "tall.PNG"))


def parse_lines(out):
    res = {}
    for l in out.splitlines():
        m = re.match(r"^(OK|SAME|SKIP|FAIL|PLAN)\s+(\S.*?)  (.*)$", l)
        if m:
            res[m.group(2)] = (m.group(1), m.group(3))
    return res


class Fit(unittest.TestCase):
    def test_fit_matches_exact_rounding(self):
        r = random.Random(5)
        for _ in range(20000):
            w, h = r.randint(1, 6000), r.randint(1, 6000)
            mw, mh = r.randint(1, 4000), r.randint(1, 4000)
            nw, nh = bio.fit(w, h, mw, mh)
            self.assertLessEqual(nw, mw); self.assertLessEqual(nh, mh)
            self.assertGreaterEqual(min(nw, nh), 1)
            if w <= mw and h <= mh:
                self.assertEqual((nw, nh), (w, h))
            else:
                s = min(Fraction(mw, w), Fraction(mh, h))
                # exact scale, round half up
                ew, eh = max(1, math.floor(w * s + Fraction(1, 2))), max(1, math.floor(h * s + Fraction(1, 2)))
                self.assertEqual((nw, nh), (min(ew, mw), min(eh, mh)))

    def test_pct(self):
        self.assertEqual(bio.pct(1000, 250), "-75%")
        self.assertEqual(bio.pct(1000, 1049), "+4%")
        self.assertEqual(bio.pct(1000, 1000), "+0%")
        self.assertEqual(bio.pct(3, 2), "-33%")

    def test_dry_run_dims_agree(self):
        r = random.Random(11)
        with tempfile.TemporaryDirectory() as d:
            inp = os.path.join(d, "in"); os.makedirs(inp)
            for i in range(120):
                w, h = r.choice([1, 2, 3, 7, 50, 333, 640, 801, 1599, 1601, 2500]), r.choice([1, 2, 5, 9, 77, 400, 1000, 1700, 3001])
                Image.new("RGB", (w, h), (i, 3, 4)).save(os.path.join(inp, "i%03d.png" % i))
            for mw, mh in ((1600, 1600), (100, 100), (333, 77), (1, 1), (5000, 64), (250, 9000)):
                outs = {}
                for name, cmd in IMPLS.items():
                    rc, so, se = run(cmd, "-i", inp, "-o", os.path.join(d, "o"), "--max-width", str(mw), "--max-height", str(mh), "--dry-run")
                    self.assertEqual(rc, 0, se)
                    outs[name] = so
                self.assertEqual(outs["python"], outs["bash"], (mw, mh))
                self.assertIn("Plan: 120 images to process", outs["bash"])
            self.assertFalse(os.path.exists(os.path.join(d, "o")))


class Run(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.inp = os.path.join(cls.tmp, "in")
        make_input(cls.inp)
        cls.before = tree_hash(cls.inp)
        cls.res = {}
        for name, cmd in IMPLS.items():
            out = os.path.join(cls.tmp, "out-" + name)
            rc, so, se = run(cmd, "-i", cls.inp, "-o", out, "--recursive")
            cls.res[name] = (rc, so, se, out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_exit_and_input_untouched(self):
        for name, (rc, so, se, out) in self.res.items():
            self.assertEqual(rc, 1, name)  # bad.jpg fails
            self.assertEqual(tree_hash(self.inp), self.before, name)
            self.assertFalse([f for r, d, fs in os.walk(out) for f in fs if "tmp-amiic" in f], name)

    def test_same_files_and_statuses(self):
        a, b = parse_lines(self.res["python"][1]), parse_lines(self.res["bash"][1])
        self.assertEqual(sorted(a), sorted(b))
        for k in a:
            if a[k][0] in ("SKIP", "FAIL"):
                self.assertEqual(a[k], b[k], k)
            else:
                self.assertIn(a[k][0], ("OK", "SAME")); self.assertIn(b[k][0], ("OK", "SAME"))
                # same dimensions in the report
                self.assertEqual(a[k][1].split("  ")[0].split(" -> ")[-1].split()[0], b[k][1].split("  ")[0].split(" -> ")[-1].split()[0], k)
        for name in ("python", "bash"):
            res = parse_lines(self.res[name][1])
            self.assertEqual(res["notes.txt"], ("SKIP", "(not a supported image)"))
            self.assertEqual(res["anim.gif"][0], "SKIP")
            self.assertEqual(res["anim.webp"], ("SKIP", "(animated)"))
            self.assertEqual(res["anim.png"], ("SKIP", "(animated)"))
            self.assertEqual(res["bad.jpg"][0], "FAIL")
            self.assertNotIn(".hidden.jpg", res)

    def test_outputs(self):
        for name, (rc, so, se, out) in self.res.items():
            got = sorted(os.path.relpath(os.path.join(r, f), out) for r, d, fs in os.walk(out) for f in fs)
            self.assertEqual(got, ["alpha.png", "palette.png", "photo.jpg", "photo2.JPEG", "pic.webp", "rot.jpg", "sub/tall.PNG", "sub/wide.jpg"], name)
            # sizes: dimensions, formats
            dims = {}
            for f in got:
                with Image.open(os.path.join(out, f)) as im:
                    dims[f] = (im.size, im.format)
            self.assertEqual(dims["sub/wide.jpg"], ((1600, 400), "JPEG"), name)
            self.assertEqual(dims["sub/tall.PNG"], ((333, 1600), "PNG"), name)   # 500x2400 -> 333.33 -> 333
            self.assertEqual(dims["rot.jpg"], ((300, 600), "JPEG"), name)        # EXIF rotation applied
            self.assertEqual(dims["pic.webp"], ((1200, 800), "WEBP"), name)
            self.assertEqual(dims["alpha.png"], ((900, 500), "PNG"), name)
            # smaller files
            for f in ("photo.jpg", "photo2.JPEG", "pic.webp", "rot.jpg", "sub/wide.jpg"):
                self.assertLess(os.path.getsize(os.path.join(out, f)), os.path.getsize(os.path.join(self.inp, f)), (name, f))

    def test_metadata_stripped_icc_kept(self):
        for name, (rc, so, se, out) in self.res.items():
            with Image.open(os.path.join(out, "rot.jpg")) as im:
                ex = im.getexif()
                self.assertEqual(dict(ex), {}, name)
                self.assertNotIn(b"CameraCo", open(os.path.join(out, "rot.jpg"), "rb").read(), name)
                self.assertTrue(im.info.get("icc_profile"), name)
            with Image.open(os.path.join(self.inp, "rot.jpg")) as im:
                self.assertTrue(im.getexif().get(0x010F))  # source did have metadata

    def test_png_lossless_and_alpha(self):
        for name, (rc, so, se, out) in self.res.items():
            for f in ("alpha.png", "palette.png"):
                a = Image.open(os.path.join(self.inp, f)).convert("RGBA")
                b = Image.open(os.path.join(out, f)).convert("RGBA")
                self.assertEqual(a.size, b.size)
                pa, pb = a.getdata(), b.getdata()
                for x, y in zip(pa, pb):
                    self.assertEqual(x[3], y[3], (name, f))
                    if x[3]:
                        self.assertEqual(x, y, (name, f))

    def test_jpeg_quality(self):
        for name, (rc, so, se, out) in self.res.items():
            for f in ("photo.jpg", "photo2.JPEG"):
                s = Image.open(os.path.join(self.inp, f)); o = Image.open(os.path.join(out, f))
                self.assertGreater(psnr(s, o), 28, (name, f))
            s = Image.open(os.path.join(self.inp, "pic.webp")); o = Image.open(os.path.join(out, "pic.webp"))
            self.assertGreater(psnr(s, o), 28, name)
            # rotated: compare with upright source
            from PIL import ImageOps
            s = ImageOps.exif_transpose(Image.open(os.path.join(self.inp, "rot.jpg"))); o = Image.open(os.path.join(out, "rot.jpg"))
            self.assertGreater(psnr(s, o), 28, name)

    def test_summary_line(self):
        for name, (rc, so, se, out) in self.res.items():
            last = so.strip().splitlines()[-1]
            self.assertRegex(last, r"^Done: 9 images, \d+ optimized, \d+ kept as is, 4 skipped, 1 failed\. \d+ -> \d+ bytes \([+-]\d+%\)\.$", name)


class Options(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.inp = os.path.join(self.tmp, "in"); os.makedirs(os.path.join(self.inp, "sub"))
        noisy(800, 600).save(os.path.join(self.inp, "a.jpg"), quality=95)
        noisy(800, 600, 2).save(os.path.join(self.inp, "sub", "b.jpg"), quality=95)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def files(self, d):
        return sorted(os.path.relpath(os.path.join(r, f), d) for r, ds, fs in os.walk(d) for f in fs)

    def test_recursive_flag(self):
        for name, cmd in IMPLS.items():
            o = os.path.join(self.tmp, "o1" + name)
            self.assertEqual(run(cmd, "-i", self.inp, "-o", o)[0], 0, name)
            self.assertEqual(self.files(o), ["a.jpg"], name)
            o = os.path.join(self.tmp, "o2" + name)
            self.assertEqual(run(cmd, "-i", self.inp, "-o", o, "--recursive")[0], 0, name)
            self.assertEqual(self.files(o), ["a.jpg", "sub/b.jpg"], name)

    def test_quality_and_size_limits(self):
        for name, cmd in IMPLS.items():
            sizes = {}
            for q in (20, 90):
                o = os.path.join(self.tmp, "q%d%s" % (q, name))
                self.assertEqual(run(cmd, "-i", self.inp, "-o", o, "--quality", str(q))[0], 0, name)
                sizes[q] = os.path.getsize(os.path.join(o, "a.jpg"))
            self.assertLess(sizes[20], sizes[90], name)
            o = os.path.join(self.tmp, "w" + name)
            run(cmd, "-i", self.inp, "-o", o, "--max-width", "200", "--max-height", "5000")
            self.assertEqual(Image.open(os.path.join(o, "a.jpg")).size, (200, 150), name)
            o = os.path.join(self.tmp, "n" + name)  # never enlarge
            run(cmd, "-i", self.inp, "-o", o, "--max-width", "5000", "--max-height", "5000")
            self.assertEqual(Image.open(os.path.join(o, "a.jpg")).size, (800, 600), name)

    def test_overwrite(self):
        for name, cmd in IMPLS.items():
            o = os.path.join(self.tmp, "ow" + name)
            run(cmd, "-i", self.inp, "-o", o)
            h = tree_hash(o)
            rc, so, se = run(cmd, "-i", self.inp, "-o", o, "--max-width", "100")
            self.assertIn("output exists", so, name); self.assertEqual(tree_hash(o), h, name)
            rc, so, se = run(cmd, "-i", self.inp, "-o", o, "--max-width", "100", "--overwrite")
            self.assertEqual(Image.open(os.path.join(o, "a.jpg")).size[0], 100, name)

    def test_dry_run_writes_nothing(self):
        for name, cmd in IMPLS.items():
            o = os.path.join(self.tmp, "dry" + name)
            rc, so, se = run(cmd, "-i", self.inp, "-o", o, "--dry-run")
            self.assertEqual(rc, 0); self.assertFalse(os.path.exists(o), name)
            self.assertIn("PLAN  a.jpg  800x600 -> 800x600", so)

    def test_usage_errors(self):
        for name, cmd in IMPLS.items():
            o = os.path.join(self.tmp, "u" + name)
            bad = [[], ["-i", self.inp], ["-o", o], ["-i", self.inp, "-o", o, "--quality", "0"],
                   ["-i", self.inp, "-o", o, "--quality", "101"], ["-i", self.inp, "-o", o, "--max-width", "abc"],
                   ["-i", self.inp, "-o", o, "--max-width", "-5"], ["-i", self.inp, "-o", o, "--max-height", "0"],
                   ["-i", self.inp, "-o", o, "--nope"], ["-i", self.inp, "-o", o, "--quality"],
                   ["-i", os.path.join(self.tmp, "missing"), "-o", o],
                   ["-i", self.inp, "-o", os.path.join(self.inp, "out")],
                   ["-i", self.inp, "-o", self.inp],
                   ["-i", self.inp, "-o", os.path.join(self.inp, "sub", "..", "x")]]
            for a in bad:
                rc, so, se = run(cmd, *a)
                self.assertEqual(rc, 2, (name, a, so, se))
            self.assertFalse(os.path.exists(o))

    def test_paths_with_spaces_and_unicode(self):
        for name, cmd in IMPLS.items():
            i2 = os.path.join(self.tmp, "my pics \u00e9")
            os.makedirs(i2, exist_ok=True)
            noisy(300, 200).save(os.path.join(i2, "caf\u00e9 photo.jpg"), quality=95)
            o = os.path.join(self.tmp, "out dir " + name)
            rc, so, se = run(cmd, "-i", i2, "-o", o)
            self.assertEqual(rc, 0, (name, se))
            self.assertTrue(os.path.exists(os.path.join(o, "caf\u00e9 photo.jpg")), name)
            self.assertIn("caf\u00e9 photo.jpg", so)

    def test_symlinks_ignored(self):
        for name, cmd in IMPLS.items():
            d = os.path.join(self.tmp, "sl" + name); os.makedirs(d)
            shutil.copy(os.path.join(self.inp, "a.jpg"), d)
            try:
                os.symlink(os.path.join(d, "a.jpg"), os.path.join(d, "ln.jpg"))
            except OSError:
                self.skipTest("no symlinks")
            o = os.path.join(self.tmp, "slo" + name)
            run(cmd, "-i", d, "-o", o)
            self.assertEqual(self.files(o), ["a.jpg"], name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
