# AETHER

**How much of a busy junction does a detector need to scan on every frame?** AETHER compares four ways to spend the same camera's processing time. The dashboard lets you step through the footage, see which areas the detector inspected and check where the tracker relied on a prediction.

[**Watch the 38-second dashboard walkthrough**](videos/AETHER.mp4) · 1280 × 720 · 25 fps · [Original frame](videos/AETHER.jpg)

[![AETHER comparing fixed and adaptive tiles at the same frame](videos/AETHER.jpg)](videos/AETHER.mp4)

If GitHub shows a file page, use **Download raw file** to play the original MP4. To check the download after cloning, run `shasum -a 256 -c videos/SHA256SUMS`.

## What changed on a Tesla T4

| Recording | Detector calls, fixed → adaptive | Processing FPS | Tracking IDF1 |
| --- | ---: | ---: | ---: |
| Junction, 213 frames | 1,300 → 452 | 4.99 → 8.47 | 62.36% → 62.07% |
| Crossing, 233 frames | 1,422 → 494 | 7.09 → 10.49 | 57.84% → 60.08% |

Adaptive scanning used about **65% fewer detector calls** than exhaustive tiles on both recordings. Rotating tiles ran a little faster at the same call budget. Full-frame detection was faster again on these runs. The [CSV](runs/comparison.csv) and [JSON](runs/comparison.json) include all four policies, the original threshold and a repeat.

Each detector call uses EdgeFirst YOLO11s at 640 × 640. Fixed tiling processes six overlapping crops per frame. Rotation and adaptive scanning start with six, then select two per frame. All three also refresh the full view every tenth frame. The adaptive policy uses motion and track uncertainty. The score threshold of 0.60 was selected using junction data.

## Run locally

Use Python 3.12 on macOS or Linux with uv and curl. The two recorded benchmarks are included. The preparation command fetches the source frames and labels from pinned public sources. The initial download needs network access.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m aether prepare junction crossing
.venv/bin/python -m aether replay junction crossing
.venv/bin/python -m aether dashboard --open
```

Open [the local dashboard](http://127.0.0.1:8765), choose a T4 run, select **Fixed / adaptive**, then drag the divider. The reference replay uses annotated boxes with IDs withheld. Measured runs use detector output. The optional third example can be prepared with `python -m aether prepare overhead` in the virtual environment.

## Verify the recorded runs

```sh
.venv/bin/python -m aether audit runs/junction/full/b23b28cbf5299e85
.venv/bin/python -m aether audit runs/crossing/full/ca992f65bd3009b1
.venv/bin/python -m unittest discover -s tests -q
```

Each audit checks source hashes and recomputes metrics from recorded boxes. The dashboard only exposes runs that match the prepared video hash. Browser tests need Chrome and the local samples. For a new Colab benchmark, authenticate the CLI locally and start with `python -m aether benchmark --scene junction --frames 12 --dry-run`. A full GPU run can consume Colab resources.

## Scope and credits

Identity and tracking scores use same-class IoU ≥0.50. Processing time includes decoding, motion estimation, scheduling, detection and tracking. It excludes model warm-up, scoring, transfer and rendering. The preview clock is assigned at 20 fps. Distances are in image pixels. The sample is too small to establish performance across cities.

Source footage and labels come from [VisDrone MOT](https://github.com/VisDrone/VisDrone-Dataset). The detector uses [EdgeFirst weights](https://huggingface.co/EdgeFirst/visdrone-yolo11-det/tree/d370ae5666e04330073575f709306c67d4c55d3b). The optional overhead example comes from [Supervisely](https://github.com/supervisely-ecosystem/oriented-bbox-video-sample-annotated).

The VisDrone footage is credited to the AISKYEYE team, Lab of Machine Learning and Data Mining, Tianjin University, China. The [team's published terms](https://aiskyeye.com/data-protection/) describe academic use and name the 2021 dataset. This experiment uses 2019 MOT. We share our annotated VisDrone demo and still for noncommercial research under [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). Source rights remain with their owners. Contact the dataset team before further reuse.
