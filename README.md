# Satriel: modesty glasses (software v0)

**Demo video:** https://drive.google.com/file/d/1er8G_Vfg0HfjiYxPKT_Mgntag5ZM2rui/view (also in [`demo/Satriel_demo.mp4`](demo/Satriel_demo.mp4))

Satriel is a pair of see-through glasses for people of faith (Muslims, Orthodox Jews, conservative Christians) who want to guard their gaze in the real world, not only on screens. This repository is the software prototype.

Software for see-through "modesty glasses": a camera finds people and hides exposed skin (or whole people) in real time. On a laptop it blurs the video. In the glasses, the same mask will darken a transparent LCD in front of the eyes.

It hides **skin, not a type of person**. It never tries to guess anyone's gender. Everything runs on the device, and nothing is recorded or uploaded.

## How it works
1. In webcam mode, **MediaPipe ImageSegmenter** (Selfie Multiclass) segments the whole frame once. This is best suited to a nearby subject.
2. For files or with `--quality`, **MediaPipe ObjectDetector** (EfficientDet-Lite0) finds people first. The segmenter then labels pixels within each crop: hair, body skin, face skin, clothes, accessories.
3. The chosen classes are blurred or blacked out. The edges are grown and feathered so nothing peeks through.

## Run it
```bash
pip install -r requirements.txt
python modesty_filter.py --download-models        # once, ~21 MB
python modesty_filter.py                          # webcam: hide exposed body skin
python modesty_filter.py --quality                # webcam: detect people first, useful for groups or distance
python modesty_filter.py --video in.mp4 --fast --out out.mp4 --no-window
python modesty_filter.py --mode person            # hide whole people
python modesty_filter.py --hair --face            # also hide hair and face
python modesty_filter.py --effect black           # solid instead of blur
python modesty_filter.py --image in.jpg --out out.jpg --no-window
python modesty_filter.py --mask-only              # white = area the LCD should darken
python modesty_filter.py --side-by-side --out demo.mp4   # record "original | filtered" for a demo video
```

Live recordings are written at the real speed the filter ran (frames are repeated, never sped up), and each frame is stamped with the measured fps and "real-time, unedited". A short memory (`--smooth`, default 0.6) keeps an area covered for a moment if one frame misses a person, so skin doesn't flash.

## Measured so far
- Tested on 3 still images: people are found, and neck, hands and arms are hidden while clothes stay visible.
- Webcam mode runs one model per frame. Quality mode runs a detector plus one segmentation pass per detected person, so throughput depends on the scene.
- The segmenter was trained on close-up "selfie" images. Accuracy on small, distant people in a street has not been measured yet.

## Next
- Run on a Jetson Orin Nano and measure frames per second.
- Drive a transparent monochrome LCD with `--mask-only`. Calibrate the camera-to-eye offset.
- Test with real users and record what they say.

## Concept renders: Ordana Satriel
<p align="center"><img src="render/satriel_hero.jpg" width="90%" alt="Ordana Satriel glasses, concept render"></p>
<p align="center"><img src="render/satriel_exploded.jpg" width="49%" alt="Inside the glasses"> <img src="render/satriel_parts.jpg" width="49%" alt="Parts for the first prototype"></p>

These are concept renders, not photos. The glasses are modelled in [`render/render_glasses.py`](render/render_glasses.py) (Blender 4.2+), and [`render/compose_labels.py`](render/compose_labels.py) adds the name and labels (Pillow):

```bash
blender -b --factory-startup -P render/render_glasses.py -- hero /tmp/hero.png 64 1920   # also: exploded, parts
python3 render/compose_labels.py /tmp/hero.png render/satriel_hero.jpg
```
Set `ORDANA_PRODUCT=<name>` to change the product name.

## Author
Yasin Arstanbekov, University of the People, Bishkek, Kyrgyzstan. Contact: YasinArstanbekov@my.uopeople.edu
