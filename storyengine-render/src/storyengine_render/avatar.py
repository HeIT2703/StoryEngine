"""Optional original illustrated narrator with approximate word-timed mouth poses."""

import math
import unicodedata
from bisect import bisect_right
from functools import lru_cache

from PIL import Image, ImageDraw

SIZE = 208


class Presenter:
    def __init__(self, timing):
        rate = timing["sample_rate"]
        self.words = []
        for clip in timing["clips"]:
            origin = clip["offset_samples"] / rate
            for word in clip["word_timestamps"]:
                if word.get("start") is None or word.get("end") is None:
                    continue
                text = unicodedata.normalize("NFD", word["word"].casefold())
                text = "".join(c for c in text if not unicodedata.combining(c)).strip()
                self.words.append((origin + word["start"], origin + word["end"], text))
        self.starts = [word[0] for word in self.words]

    def pose(self, seconds):
        index = bisect_right(self.starts, seconds) - 1
        mouth = "rest"
        if index >= 0:
            start, end, text = self.words[index]
            if start <= seconds < end and text:
                progress = (seconds - start) / (end - start)
                if text[0] in "bmp" and progress < 0.22:
                    mouth = "rest"
                elif any(c in "ou" for c in text):
                    mouth = "round"
                elif any(c in "iey" for c in text):
                    mouth = "wide"
                else:
                    mouth = "open"
        blink = seconds % 4.7 > 4.56
        bob = round(2 * math.sin(seconds * math.pi))
        return portrait(mouth, blink), bob


@lru_cache(maxsize=8)
def portrait(mouth, blink):
    image = Image.new("RGBA", (SIZE * 2, SIZE * 2))
    draw = ImageDraw.Draw(image)

    def ellipse(box, color):
        draw.ellipse(tuple(2 * x for x in box), fill=color)

    ellipse((7, 9, 201, 203), (12, 23, 34, 211))
    ellipse((13, 15, 195, 197), (38, 55, 66, 255))
    ellipse((20, 19, 188, 190), (65, 90, 97, 255))
    ellipse((33, 117, 175, 191), (24, 39, 52, 255))
    ellipse((51, 125, 151, 166), (49, 79, 94, 255))
    ellipse((82, 105, 125, 155), (177, 114, 91, 255))
    ellipse((52, 30, 156, 137), (54, 35, 38, 255))
    ellipse((63, 48, 145, 140), (191, 127, 98, 255))
    ellipse((65, 47, 139, 133), (239, 174, 133, 255))
    ellipse((65, 46, 107, 89), (248, 189, 147, 255))
    ellipse((49, 29, 123, 69), (62, 40, 42, 255))
    ellipse((111, 31, 150, 69), (62, 40, 42, 255))
    ellipse((56, 34, 111, 49), (96, 60, 52, 255))
    for x in (85, 118):
        ellipse((x - 5, 82 if blink else 79, x + 5, 84 if blink else 88), (55, 40, 45, 255))
    ellipse((99, 89, 109, 103), (211, 141, 106, 255))
    mw, mh = {"rest": (19, 3), "round": (13, 15), "wide": (26, 7), "open": (21, 13)}[mouth]
    ellipse((104 - mw // 2, 113 - mh // 2, 104 + mw // 2, 113 + mh // 2), (112, 57, 56, 255))
    if mh > 7:
        ellipse((98, 115, 110, 119), (188, 97, 99, 255))
    return image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
