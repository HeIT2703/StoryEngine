"""Compositing and fractional-pixel camera motion on one continuous frame grid."""

import math
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .avatar import Presenter
from .editorial import CAMERAS
from .looks import look
from .looks import transition as optical_transition
from .plan import FPS, HEIGHT, WIDTH, checked


def ease(t):
    t = max(0.0, min(1.0, t))
    return t**3 * (10 + t * (-15 + 6*t))


def _camera(shot, frame):
    progress = ease((frame - shot["start"]) / max(1, shot["end"] - shot["start"] - 1))
    length = (shot["end"] - shot["start"]) / FPS
    travel = min(1.0, length / 4)
    movement = shot["motion"]
    if movement == "hold":
        return 1.005, 0.0, 0.0
    if movement == "pull":
        return 1.025 + travel * (1 - progress) * 0.055, 0.0, 0.0
    if movement.startswith("pan_"):
        dx = 1.25 * (progress - 0.5)
        return 1.045 + 0.015 * travel, (dx if movement == "pan_right" else -dx) if movement != "pan_up" else 0.0, -dx if movement == "pan_up" else 0.0
    increase = 0.022 if movement == "detail" else 0.067
    return 1.015 + progress * travel * increase, 0.0, -0.09 * progress


def _mark(text, font, opacity=1.0):
    face = ImageFont.truetype(str(font), 29)
    bounds = face.getbbox(text)
    width = bounds[2] - bounds[0] + 40
    image = Image.new("RGBA", (width, 53))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width - 1, 52), radius=15, fill=(11, 20, 34, round(185 * opacity)))
    draw.text((20 - bounds[0], (53 - bounds[3] + bounds[1]) // 2 - bounds[1]), text,
              font=face, fill=(246, 246, 247, round(255 * opacity)))
    return image


def _chapter(title, font):
    face = ImageFont.truetype(str(font), 35)
    text = title.replace("\n", " ")
    while face.getlength(text) > 760:
        text = text[:-2].rstrip() + "…"
    width = math.ceil(face.getlength(text)) + 63
    image = Image.new("RGBA", (width, 78))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width - 1, 77), radius=12, fill=(13, 19, 29, 217))
    draw.rounded_rectangle((12, 15, 17, 63), radius=2, fill=(227, 183, 108, 255))
    draw.text((31, 15), text, font=face, fill=(247, 242, 227, 255))
    return image


def _sticker(image):
    rgba = np.asarray(image.convert("RGBA"))
    alpha = rgba[:, :, 3:4].astype(np.float32) / 255
    return rgba[:, :, :3][:, :, ::-1].astype(np.float32) * alpha, alpha


def _over(frame, sticker, x, y, opacity=1.0):
    if opacity <= 0:
        return
    colors, alpha = sticker
    ix, iy = math.floor(x), math.floor(y)
    frac_x, frac_y = x - ix, y - iy
    height, width = colors.shape[:2]
    if frac_x > .001 or frac_y > .001:
        translation = np.float32([[1, 0, frac_x], [0, 1, frac_y]])
        width, height = width + 1, height + 1
        colors = cv2.warpAffine(colors, translation, (width, height))
        alpha = cv2.warpAffine(alpha, translation, (width, height))[..., None]
    region = frame[iy:iy + height, ix:ix + width]
    region[:] = (region * (1 - opacity * alpha) + opacity * colors + 0.5).astype(np.uint8)


def watermark_pose(frame, width, period):
    left, right = 48, WIDTH - width - 48
    points = ((right, 45), (right, 375), (right, 645), (left, 645),
              (left, 375), (left, 45), ((left + right) / 2, 45))
    state, within = divmod(frame, round(period * FPS))
    a = points[state % len(points)]
    b = points[(state + 1) % len(points)]
    travel = min(2.25 * FPS, period * FPS / 3)
    t = ease((within - (period * FPS - travel)) / travel)
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, 1 - .36 * math.sin(math.pi * t)


def _camera_matrix(shot, frame, iw, ih):
    movement = shot["motion"]
    if movement in CAMERAS:
        length = (shot["end"] - shot["start"]) / FPS
        begin = shot.get("camera_start", shot["start"])
        finish = shot.get("camera_end", shot["end"])
        t = max(0.0, min(1.0, (frame - begin) / max(1, finish - begin - 1)))
        phase = .26*t + .74*ease(t) if "camera_start" in shot else ease(t)
        strength = shot["strength"] * min(1.0, .32 + length / 5.5)
        a, b = CAMERAS[movement]
        zoom, dx, dy, degrees = (v + (q-v)*phase for v, q in zip(a, b, strict=True))
        zoom = 1.006 + strength*(zoom - 1.006)
        dx, dy, degrees = dx*strength, dy*strength, degrees*strength
        if "camera_start" in shot and length > 12:
            drift = min((length - 12) / 8, 1) * strength
            sec = (frame - begin) / FPS
            dx += .085 * drift * math.sin(sec * .53)
            dy += .07 * drift * math.sin(sec * .41 + 1)
    else:
        zoom, dx, dy = _camera(shot, frame)
        degrees = 0.0
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    w, h = WIDTH - 1, HEIGHT - 1
    cover_x, cover_y = abs(c)*w + abs(s)*h, abs(s)*w + abs(c)*h
    scale = zoom * max((cover_x + 1) / iw, (cover_y + 1) / ih)
    cx = ((iw - 1) - cover_x/scale) * dx/2 + (iw - 1)/2
    cy = ((ih - 1) - cover_y/scale) * dy/2 + (ih - 1)/2
    return np.array([
        [c/scale, -s/scale, cx - (c*w - s*h)/(2*scale)],
        [s/scale, c/scale, cy - (s*w + c*h)/(2*scale)],
    ], np.float64)


def _asset(path, sha256):
    blob = np.frombuffer(checked(Path(path), sha256).read_bytes(), np.uint8)
    image = cv2.imdecode(blob, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Không đọc được ảnh B: {path}")
    return image


class Compositor:
    def __init__(self, plan, timing, branding):
        self.shots = plan["shots"]
        self.starts = [row["start"] for row in self.shots]
        self.intro_end = plan["intro_end"]
        self.branding = branding
        threads = min(4, cv2.getNumberOfCPUs())
        cv2.setNumThreads(threads)
        self.presenter = Presenter(timing) if branding["avatar"] != "off" else None
        self._sprites = {}
        self.asset = lru_cache(maxsize=5)(_asset)
        self.still_frames = lru_cache(maxsize=3)(self._still_frame)
        self.chapters = [(round(row["start_sample"] * FPS / plan["sample_rate"]), row["title"])
                         for row in plan["chapters"] if row["kind"] == "chapter"]
        self.chapter_starts = [row[0] for row in self.chapters]
        self.chapter_stamp = lru_cache(maxsize=4)(lambda title: _sticker(_chapter(title, branding["font"])))
        self.logo = None
        self.watermark = None
        if branding["logo"]:
            with Image.open(checked(Path(branding["logo"]), branding["logo_sha256"])) as image:
                rgba = image.convert("RGBA")
                rgba.thumbnail((280, 94), Image.Resampling.LANCZOS)
                self.logo = _sticker(rgba)
        elif branding["brand"]:
            self.logo = _sticker(_mark(branding["brand"], branding["font"]))
        if branding["watermark"]:
            self.watermark = _sticker(_mark(branding["watermark"], branding["font"], 0.46))

    def camera(self, shot, frame):
        if shot["motion"] == "still" and shot.get("effect") in {"none", "shadow_falloff"}:
            return self.still_frames(shot["image"], shot["sha256"], shot["effect"], shot["strength"]).copy()
        image = self.asset(shot["image"], shot["sha256"])
        pixels = self._warp(image, shot, frame)
        if shot.get("effect", "none") != "none":
            phase = ease((frame - shot["start"]) / max(1, shot["end"] - shot["start"] - 1))
            pixels = look(pixels, shot["effect"], shot["strength"], phase, shot["shot"])
        return pixels

    def _still_frame(self, path, sha256, effect, strength):
        shot = {"motion": "still", "strength": strength, "start": 0, "end": 24}
        pixels = self._warp(self.asset(path, sha256), shot, 0)
        return look(pixels, effect, strength, 0, 0)

    @staticmethod
    def _warp(image, shot, frame):
        ih, iw = image.shape[:2]
        matrix = _camera_matrix(shot, frame, iw, ih)
        return cv2.warpAffine(image, matrix, (WIDTH, HEIGHT),
                              flags=cv2.WARP_INVERSE_MAP | cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REPLICATE)

    def image(self, frame):
        i = bisect_right(self.starts, frame) - 1
        next_shot = self.shots[i + 1] if i + 1 < len(self.shots) else None
        incoming = self.shots[i]
        if next_shot and frame >= next_shot["start"] - next_shot["overlap"] // 2:
            incoming, i = next_shot, i + 1
        span = incoming["overlap"]
        left = incoming["start"] - span // 2
        if span > 1 and i and left <= frame < left + span:
            progress = ease((frame - left) / (span - 1))
            outgoing = self.camera(self.shots[i - 1], frame)
            current = self.camera(incoming, frame)
            frame_pixels = optical_transition(outgoing, current, incoming["transition"], progress,
                                              incoming.get("direction", 1), incoming.get("strength", 1))
        else:
            frame_pixels = self.camera(incoming, frame)
        if self.logo and frame < (self.intro_end or 12 * FPS):
            _over(frame_pixels, self.logo, 48, 42)
        if self.watermark:
            period = self.branding.get("watermark_period")
            width = self.watermark[0].shape[1]
            x, y, opacity = watermark_pose(frame, width, period) if period else (WIDTH-width-46, 45, 1)
            _over(frame_pixels, self.watermark, x, y, opacity)
        if self.branding.get("chapter_cards"):
            index = bisect_right(self.chapter_starts, frame) - 1
            if index >= 0:
                at, title = self.chapters[index]
                age = (frame-at)/FPS
                if 0 <= age < 4.6:
                    opacity = ease(age / .38) * ease((4.6 - age) / .85)
                    _over(frame_pixels, self.chapter_stamp(title), 49 + 13*(1-ease(age/.38)), 116, opacity)
        if self.presenter and (self.branding["avatar"] == "always" or frame < (self.intro_end or 25*FPS)):
            sprite, bob = self.presenter.pose((frame + 0.5) / FPS)
            _over(frame_pixels, self._avatar_sticker(sprite), WIDTH-246, 726+bob)
        return frame_pixels

    def _avatar_sticker(self, sprite):
        key = id(sprite)
        if key not in self._sprites:
            self._sprites[key] = sprite, _sticker(sprite)
        return self._sprites[key][1]
