"""Low-cost optical accents and soft transitions before adding subtitles and branding."""

import math
from functools import lru_cache

import cv2
import numpy as np

from .plan import HEIGHT, WIDTH

SMALL = (WIDTH // 8, HEIGHT // 8)


@lru_cache(maxsize=1)
def edge_mask():
    yy, xx = np.ogrid[-1:1:complex(HEIGHT), -1:1:complex(WIDTH)]
    return np.clip(((xx * xx + yy * yy) - .29) * .63, 0, 1).astype(np.float32)


@lru_cache(maxsize=1)
def black_frame():
    return np.zeros((HEIGHT, WIDTH, 3), np.uint8)


@lru_cache(maxsize=1)
def wipe_positions():
    return np.linspace(-.12, 1.12, WIDTH, dtype=np.float32)[None, :, None]


@lru_cache(maxsize=4)
def reveal_map(effect, direction):
    y, x = np.mgrid[0:1:complex(SMALL[1]), 0:1:complex(SMALL[0])]
    if effect == "soft_iris":
        distance = np.hypot((x - .5) * (WIDTH / HEIGHT), y - .46)
        return (distance / distance.max()).astype(np.float32)
    if direction < 0:
        x = 1 - x
    return (.72 * x + .28 * y).astype(np.float32)


@lru_cache(maxsize=1)
def film_tables():
    levels = np.arange(256, dtype=np.float32) / 255
    linear = np.where(levels <= .04045, levels / 12.92, ((levels+.055)/1.055)**2.4).astype(np.float32)
    light = np.linspace(0, 1, 4096, dtype=np.float32)
    srgb = np.where(light <= .0031308, light * 12.92, 1.055*light**(1/2.4)-.055)
    return linear, np.rint(srgb * 255).astype(np.uint8)


def _matte_blend(previous, current, image_map, t, feather):
    value = np.clip((t * (1 + 2 * feather) - image_map) / (2 * feather), 0, 1)
    value = value*value*(3 - 2*value)
    alpha = cv2.resize(value, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
    return cv2.blendLinear(previous, current, 1-alpha, alpha)


def _zoom(frame, zoom):
    center = ((WIDTH - 1) / 2, (HEIGHT - 1) * .47)
    matrix = cv2.getRotationMatrix2D(center, 0, zoom)
    return cv2.warpAffine(frame, matrix, (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT_101)


def soft_blur(image, sigma):
    small = cv2.resize(image, SMALL, interpolation=cv2.INTER_AREA)
    blur = cv2.GaussianBlur(small, (0, 0), sigma)
    return cv2.resize(blur, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)


def look(image, effect, amount, phase, number):
    if effect == "none":
        return image
    if effect == "practical_glow":
        small = cv2.resize(image, SMALL, interpolation=cv2.INTER_AREA)
        luma = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mask = np.clip((luma.astype(np.float32) - 168) / 85, 0, 1)
        highlights = (small.astype(np.float32) * mask[..., None]).astype(np.uint8)
        halo = cv2.resize(cv2.GaussianBlur(highlights, (0, 0), 4.2), (WIDTH, HEIGHT))
        gain = amount * (.17 + .045 * math.sin(phase * math.pi))
        return cv2.addWeighted(image, 1, halo, gain, 0)
    if effect == "cloud_veil":
        yy, xx = np.ogrid[0:1:complex(SMALL[1]), 0:1:complex(SMALL[0])]
        band = np.exp(-((yy - .52 - .08 * np.sin(xx * 5 + phase * 2)) / .24) ** 2)
        veil = cv2.resize((band[..., None] * (44, 34, 28)).astype(np.uint8), (WIDTH, HEIGHT))
        return cv2.addWeighted(image, 1, veil, .42 * amount, 0)
    if effect == "rain_glass":
        glass = np.zeros_like(image)
        for drop in range(17):
            x = (drop * 161 + number * 19 + round(phase * 12)) % WIDTH
            y = (drop * 293 + number * 53 + round(phase * 145)) % HEIGHT
            cv2.line(glass, (x, y), (x - 7, y + 33), (130, 114, 99), 1, cv2.LINE_AA)
        return cv2.addWeighted(image, 1, glass, .21 * amount, 0)
    mask = edge_mask()
    if effect == "edge_focus":
        blur = soft_blur(image, 1.1)
        mix = mask * amount * (.42 - .16 * phase)
        return cv2.blendLinear(image, blur, 1 - mix, mix)
    # Keep the center legible while reducing glare around a tight reaction.
    mix = mask * (amount * .18)
    return cv2.blendLinear(image, black_frame(), 1 - mix, mix)


def transition(previous, current, effect, progress, direction, amount):
    t = progress
    if t <= 0:
        return previous
    if t >= 1:
        return current
    if effect == "dip":
        return cv2.addWeighted(previous, max(0, 1-2*t), current, max(0, 2*t-1), 0)
    if effect == "soft_wipe":
        position = wipe_positions()
        if direction < 0:
            position = position[:, ::-1, :]
        alpha = np.clip((t * 1.54 - .27 - position) * 5.5 + .5, 0, 1)
        return (previous * (1 - alpha) + current * alpha + .5).astype(np.uint8)
    if effect == "film_dissolve":
        linear, srgb = film_tables()
        blend = cv2.addWeighted(cv2.LUT(previous, linear), 1-t, cv2.LUT(current, linear), t, 0)
        return srgb[np.rint(blend * 4095).astype(np.int32)]
    if effect in {"diagonal_wipe", "soft_iris"}:
        return _matte_blend(previous, current, reveal_map(effect, direction), t,
                            .125 if effect == "diagonal_wipe" else .18)
    if effect == "luma_reveal":
        small = cv2.resize(current, SMALL, interpolation=cv2.INTER_AREA)
        luma = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (0, 0), 2).astype(np.float32)
        low, high = np.percentile(luma, (8, 92))
        luma -= low
        luma *= 1 / max(24, high-low)
        position = reveal_map("diagonal_wipe", direction)
        # Enter through the incoming shot's own light, with spatial direction to avoid flicker.
        return _matte_blend(previous, current, .69 * (1-np.clip(luma, 0, 1)) + .31*position, t, .20)
    if effect in {"slide_blend", "whip_pan"}:
        distance = 166 if effect == "whip_pan" else 112
        delta = distance * direction * amount
        previous = cv2.warpAffine(previous, np.float32([[1, 0, -delta*t], [0, 1, 0]]),
                                   (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
        current = cv2.warpAffine(current, np.float32([[1, 0, delta*(1-t)], [0, 1, 0]]),
                                  (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    if effect == "cross_zoom":
        previous = _zoom(previous, 1 + .16*t*amount)
        current = _zoom(current, 1 + .15*(1-t)*amount)
    blend = cv2.addWeighted(previous, 1-t, current, t, 0)
    if effect in {"lens_dissolve", "cross_zoom"}:
        blur = .46 * math.sin(math.pi*t) * amount
        return cv2.addWeighted(blend, 1-blur, soft_blur(blend, 1.7), blur, 0)
    if effect == "whip_pan":
        blur = .52 * math.sin(math.pi*t) * amount
        return cv2.addWeighted(blend, 1-blur, cv2.blur(blend, (31, 1)), blur, 0)
    if effect == "light_bridge":
        lift = 14 * math.sin(math.pi*t)**2 * amount
        return cv2.addWeighted(blend, 1, blend, 0, lift)
    return blend
