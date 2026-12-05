"""Modesty filter v0: hide exposed skin (or whole people) in a camera feed.

Pipeline, all on-device, nothing is saved or uploaded:
  1. MediaPipe ObjectDetector (EfficientDet-Lite0) finds people in the frame.
  2. MediaPipe ImageSegmenter (Selfie Multiclass) labels every pixel of each person:
     0 background, 1 hair, 2 body-skin, 3 face-skin, 4 clothes, 5 accessories.
  3. The chosen classes are blurred or blacked out. The same mask can drive a
     transparent dimming LCD in glasses later (--mask-only).

It hides skin, not a type of person: it does not try to guess anyone's gender.

Usage:
    pip install -r requirements.txt
    python modesty_filter.py --download-models          # once, ~21 MB
    python modesty_filter.py                            # webcam, fast full-frame segmentation
    python modesty_filter.py --quality                  # detect and segment each person separately
    python modesty_filter.py --mode person              # hide whole people
    python modesty_filter.py --image photo.jpg --out result.jpg
    python modesty_filter.py --video street.mp4 --out filtered.mp4
    python modesty_filter.py --mask-only                # white = area to dim (for the LCD)
    python modesty_filter.py --side-by-side --out demo.mp4   # record "before | after" for a demo video
"""

import argparse
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
DETECTOR_URL = ("https://huggingface.co/litert-community/MediaPipe-ObjectDetector-EfficientDet-Lite0"
                "/resolve/main/efficientdet_lite0_int8.tflite")
SEGMENTER_URL = ("https://huggingface.co/litert-community/MediaPipe-ImageSegmenter-Selfie-Multiclass"
                 "/resolve/main/selfie_multiclass_256x256.tflite")
DETECTOR = MODELS / "efficientdet_lite0_int8.tflite"
SEGMENTER = MODELS / "selfie_multiclass_256x256.tflite"

HAIR, BODY_SKIN, FACE_SKIN, CLOTHES, ACCESSORIES = 1, 2, 3, 4, 5


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group()
    src.add_argument("--camera", type=int, default=0, help="camera index (default 0)")
    src.add_argument("--video", help="video file")
    src.add_argument("--image", help="single image")
    p.add_argument("--out", help="save the result (image or .mp4) instead of only showing it")
    p.add_argument("--mode", choices=["skin", "person"], default="skin",
                   help="skin: hide exposed body skin (default). person: hide the whole person")
    p.add_argument("--hair", action="store_true", help="also hide hair (skin mode)")
    p.add_argument("--face", action="store_true", help="also hide the face (skin mode)")
    p.add_argument("--effect", choices=["blur", "black", "gray"], default="blur")
    p.add_argument("--grow", type=int, default=12, help="pixels to grow the mask so edges stay covered")
    p.add_argument("--min-score", type=float, default=0.4, help="person detection confidence")
    p.add_argument("--max-people", type=int, default=6)
    speed = p.add_mutually_exclusive_group()
    speed.add_argument("--fast", dest="fast", action="store_true",
                       help="segment the full frame once (default for webcam)")
    speed.add_argument("--quality", dest="fast", action="store_false",
                       help="detect people first and segment each crop (default for files)")
    p.set_defaults(fast=None)
    p.add_argument("--mask-only", action="store_true", help="output the mask (white = dim) for an LCD")
    p.add_argument("--side-by-side", action="store_true", help="show/record original and filtered next to each other")
    p.add_argument("--smooth", type=float, default=0.6,
                   help="0-0.95: keep covering for a moment if a frame misses someone (less flicker, video only)")
    p.add_argument("--download-models", action="store_true", help="download the two models and exit")
    p.add_argument("--no-window", action="store_true", help="don't open a preview window")
    args = p.parse_args()
    if args.fast is None:
        args.fast = not (args.image or args.video)
    return args


def download_models():
    MODELS.mkdir(exist_ok=True)
    for url, path in ((DETECTOR_URL, DETECTOR), (SEGMENTER_URL, SEGMENTER)):
        if not path.exists():
            print("downloading", path.name)
            urllib.request.urlretrieve(url, path)
    print("models ready in", MODELS)


class ModestyFilter:
    def __init__(self, args):
        if not SEGMENTER.exists() or (not args.fast and not DETECTOR.exists()):
            raise SystemExit("Models missing. Run: python modesty_filter.py --download-models")
        self.args = args
        self.detector = None
        if not args.fast:
            self.detector = vision.ObjectDetector.create_from_options(vision.ObjectDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(DETECTOR)),
                score_threshold=args.min_score, max_results=args.max_people,
                category_allowlist=["person"]))
        self.segmenter = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(SEGMENTER)),
            output_category_mask=True, output_confidence_masks=False))
        if args.mode == "person":
            self.classes = [HAIR, BODY_SKIN, FACE_SKIN, CLOTHES, ACCESSORIES]
        else:
            self.classes = [BODY_SKIN] + ([HAIR] if args.hair else []) + ([FACE_SKIN] if args.face else [])
        self.class_mask = np.zeros(256, np.uint8)
        self.class_mask[self.classes] = 255
        self.grow_kernel = None
        if args.grow > 0:
            k = 2 * args.grow + 1
            self.grow_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        self.prev = None  # previous mask, for temporal smoothing

    def segment_mask(self, rgb):
        result = self.segmenter.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        cats = result.category_mask.numpy_view()
        if cats.ndim == 3:
            cats = cats[..., 0]
        if cats.shape != rgb.shape[:2]:
            cats = cv2.resize(cats, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_NEAREST)
        return self.class_mask[cats]

    def detect_mask(self, rgb):
        h, w = rgb.shape[:2]
        full = np.zeros((h, w), np.uint8)
        boxes = []
        result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        for det in result.detections:
            b = det.bounding_box
            pad_x, pad_y = int(b.width * 0.12), int(b.height * 0.06)
            x0, y0 = max(0, b.origin_x - pad_x), max(0, b.origin_y - pad_y)
            x1, y1 = min(w, b.origin_x + b.width + pad_x), min(h, b.origin_y + b.height + pad_y)
            if x1 - x0 < 16 or y1 - y0 < 16:
                continue
            boxes.append((x0, y0, x1, y1))
            crop = np.ascontiguousarray(rgb[y0:y1, x0:x1])
            hide = self.segment_mask(crop)
            full[y0:y1, x0:x1] = np.maximum(full[y0:y1, x0:x1], hide)
        return full, boxes

    def mask(self, bgr):
        """Return a frame-sized uint8 mask and any detected person boxes."""
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        if self.detector is None:
            full, boxes = self.segment_mask(rgb), []
        else:
            full, boxes = self.detect_mask(rgb)
        if self.grow_kernel is not None and full.any():
            full = cv2.dilate(full, self.grow_kernel)
        return full, boxes

    def apply(self, bgr, smooth=0.0):
        m, boxes = self.mask(bgr)
        if smooth > 0:
            # Fade the old mask out instead of dropping it, so a missed frame never reveals skin.
            if self.prev is not None and self.prev.shape == m.shape:
                m = np.maximum(m, (self.prev.astype(np.float32) * min(smooth, 0.95)).astype(np.uint8))
            self.prev = m
        if self.args.mask_only:
            return cv2.cvtColor(m, cv2.COLOR_GRAY2BGR), boxes, m
        if not m.any():
            return bgr, boxes, m
        if self.args.effect == "blur":
            # In fast mode the smaller image provides the blur without a second
            # full-resolution filter. Keep the original blur in quality mode.
            h, w = bgr.shape[:2]
            scale = 0.025 if self.args.fast else 0.04
            small = cv2.resize(bgr, (max(1, round(w * scale)), max(1, round(h * scale))),
                               interpolation=cv2.INTER_AREA)
            cover = cv2.resize(small, (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_LINEAR)
            if not self.args.fast:
                k = max(31, (min(bgr.shape[:2]) // 10) | 1)
                cover = cv2.GaussianBlur(cover, (k, k), 0)
        elif self.args.effect == "black":
            cover = np.zeros_like(bgr)
        else:
            cover = np.full_like(bgr, 128)
        alpha = cv2.GaussianBlur(m, (21, 21), 0).astype(np.float32)[..., None] / 255.0
        out = (bgr * (1 - alpha) + cover * alpha).astype(np.uint8)
        return out, boxes, m


def side_by_side(original, filtered, note=""):
    """Original on the left, filtered on the right, with labels."""
    left, right = original.copy(), filtered.copy()
    for img, text in ((left, "ORIGINAL"), (right, "FILTERED")):
        cv2.rectangle(img, (0, 0), (img.shape[1], 40), (20, 20, 20), -1)
        cv2.putText(img, text, (14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    if note:
        cv2.putText(right, note, (14, right.shape[0] - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    return np.hstack([left, np.full((left.shape[0], 6, 3), 255, np.uint8), right])


def run_filter(args, f):
    if args.image:
        img = cv2.imread(args.image)
        if img is None:
            raise SystemExit(f"Can't read {args.image}")
        t = time.time()
        out, boxes, m = f.apply(img)
        if args.side_by_side:
            out = side_by_side(img, out)
        summary = "full-frame mask" if args.fast else f"{len(boxes)} people"
        print(f"{summary}, {100 * (m > 0).mean():.1f}% of the frame hidden, "
              f"{(time.time() - t) * 1000:.0f} ms")
        if args.out:
            cv2.imwrite(args.out, out)
        if not args.no_window:
            cv2.imshow("Modesty filter", out)
            cv2.waitKey(0)
        return

    cap = cv2.VideoCapture(args.video if args.video else args.camera)
    if not cap.isOpened():
        raise SystemExit("Could not open the camera or video")
    writer = None
    live = args.video is None          # live camera: record at wall-clock speed, never sped up
    out_fps = 25.0 if live else (cap.get(cv2.CAP_PROP_FPS) or 25.0)
    fps, n, t0 = 0.0, 0, time.time()
    start, written = time.time(), 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        out, boxes, _ = f.apply(frame, smooth=args.smooth)
        n += 1
        if time.time() - t0 >= 1.0:
            fps, n, t0 = n / (time.time() - t0), 0, time.time()
        summary = "fast mode" if args.fast else f"{len(boxes)} people"
        note = f"{summary} | {fps:.1f} fps on this computer"
        if live:
            note += " | real-time, unedited"
        if args.side_by_side:
            out = side_by_side(frame, out, note)
        if args.out:
            if writer is None:
                h, w = out.shape[:2]
                writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"), out_fps, (w, h))
            if live:
                # Repeat frames so the file plays back at the speed it really ran.
                due = int((time.time() - start) * out_fps)
                for _ in range(max(1, due - written)):
                    writer.write(out)
                    written += 1
            else:
                writer.write(out)
        if not args.no_window:
            if not args.side_by_side:
                cv2.putText(out, f"{summary}  {fps:.1f} fps", (12, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            cv2.imshow("Modesty filter", out)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    cap.release()
    if writer:
        writer.release()
    cv2.destroyAllWindows()


def main():
    args = parse_args()
    if args.download_models:
        download_models()
        return
    f = ModestyFilter(args)
    try:
        run_filter(args, f)
    finally:
        f.segmenter.close()
        if f.detector is not None:
            f.detector.close()


if __name__ == "__main__":
    main()
