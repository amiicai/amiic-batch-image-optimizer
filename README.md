# AMIIC Batch Image Optimizer

![License: MIT](https://img.shields.io/badge/license-MIT-blue) ![Python](https://img.shields.io/badge/Python-3.8%2B-3776ab) ![Bash](https://img.shields.io/badge/Bash-4eaa25)

A free command-line tool by AMIIC AI. It shrinks a folder of JPG, PNG and WebP images for the web: it resizes big ones, compresses them, fixes phone-photo rotation and removes hidden camera data such as GPS location. Your originals are never changed.

It is written twice: **Python** (uses Pillow) and **Bash** (uses ImageMagick). Both follow the same size rules and the same report format.

## Install what you need

- Python version: `pip install Pillow`
- Bash version: ImageMagick 6 or 7 (`apt install imagemagick`, `brew install imagemagick`). On Windows use WSL or Git Bash.

**Try it in your browser: https://amiic-batch-image-optimizer.pages.dev/**

## Use it

```bash
python3 python/batch_image_optimizer.py -i covers -o covers-small
bash bash/batch-image-optimizer.sh -i covers -o covers-small --max-width 1200 --quality 80
```

Example output (Python version, a folder with 3 files; the Bash version prints the same layout with slightly different sizes):

```
SKIP  notes.txt  (not a supported image)
OK    photo.jpg  1200x800 -> 1200x800  851171 -> 217918 bytes (-74%)
OK    sub/wide.jpg  2000x500 -> 1600x400  443150 -> 115104 bytes (-74%)
SAME  tiny.png  40x30  102 bytes (kept original, not smaller)
Done: 3 images, 2 optimized, 1 kept as is, 1 skipped, 0 failed. 1294423 -> 333124 bytes (-74%).
```

| Option | What it does |
|---|---|
| `-i`, `--input DIR` | Folder with images |
| `-o`, `--output DIR` | Folder for the results. Must be outside the input folder |
| `--max-width N` / `--max-height N` | Fit inside this box, keep the shape, never enlarge (default 1600 x 1600) |
| `--quality N` | 1 to 100 for JPG and WebP (default 82) |
| `--recursive` | Include sub-folders (the folder layout is copied) |
| `--overwrite` | Replace files that already exist in the output folder |
| `--dry-run` | Show the plan, write nothing |

Exit codes: `0` ok, `1` some image failed, `2` bad usage.

## What it does to each file

- Resizes only when the image is bigger than the box. Sizes are rounded with whole-number maths, so both versions pick the same size.
- Applies the EXIF rotation, then removes metadata (camera, GPS, text notes). The ICC colour profile is kept so colours stay right.
- JPG: re-encoded at your quality, progressive. PNG: lossless, no pixel changes. WebP: re-encoded at your quality.
- If the result is not smaller and the image was not resized, it copies your **original** file instead (status `SAME`). That copy keeps its metadata.
- Skipped: other file types, GIFs, animated WebP and animated PNG, hidden files, symbolic links, and anything over 100 megapixels (reported as failed).
- A file that cannot be read is reported as `FAIL` and the rest continue.

## Browser version

Prefer not to install anything? Open **https://amiic-batch-image-optimizer.pages.dev/**. It is one page (`web/index.html`) that you can also open from your own disk. Add images, pick a size box and quality, then download each result or all of them as a zip. Your images stay on your device and nothing is uploaded.

The size rules are the same as the command line (fit inside the box, never enlarge, keep the original if it is not resized and not smaller, skip animated PNG and WebP). The whole-number size maths was checked against the Python version on 3,000 random sizes with no differences.

How it differs from the command line:

- The browser re-encodes the image. Metadata is removed, but the ICC colour profile is dropped too (the command line keeps it).
- PNG files are not squeezed as hard, so they come out larger than the command-line version's.
- Resizing uses the browser's smoothing, not Lanczos, so pixels differ a little even when sizes match.
- Images of about 50 megapixels or more fail, and fewer on some phones (the command line allows 100).
- WebP output needs a browser that can write WebP. If yours cannot, the file is marked FAIL.
- No recursive or overwrite settings. A picked folder always includes its sub-folders. Hidden files are skipped.
- Tested in Chromium and Firefox at 8 screen sizes. Not tested: real phones, Safari, Windows.

## Limits

- The two versions use different encoders. File sizes differ a little, and a file that is only barely compressible can be `OK` in one and `SAME` in the other. Sizes, formats, rotation, alpha and the skip rules match.
- A lossless WebP is re-encoded as lossy WebP at `--quality`.
- A JPG that was already saved at a low quality can come out the same size or larger. You get the original back in that case (see above).
- Always check a few results by eye before you replace anything.

## Tested on

Python 3.10 with Pillow 12, Bash 5.1 with ImageMagick 7.1, Linux. The Bash script avoids Bash 4-only features so it should run on the Bash 3.2 that ships with macOS, but that is **not tested**. Not tested: macOS, Windows (WSL or Git Bash), ImageMagick 6.

## Tests

```bash
python3 tests/run_tests.py
```

Needs `python3`, Pillow, `bash` and ImageMagick. The tests check the size maths against exact fractions on 20,000 random sizes, 120 random images with 6 different size boxes (both versions must print the same plan), rotation, metadata removal, colour profile, PNG pixels and transparency, JPEG and WebP quality, animated files, a corrupt file, options, exit codes, unicode and space paths, symbolic links, and that your input folder is untouched.

## Privacy

Runs on your computer. Nothing is uploaded.

MIT licence. Made by AMIIC AI.
