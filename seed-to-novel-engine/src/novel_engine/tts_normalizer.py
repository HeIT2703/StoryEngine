"""Conservative Vietnamese spoken-number normalization, never a manuscript rewrite."""

import re
from datetime import date

DIGITS = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")


def number_words(number):
    number = int(number)
    if number == 0:
        return DIGITS[0]
    if number < 0:
        return "âm " + number_words(-number)

    def group(n, padded=False):
        hundreds, rest = divmod(n, 100)
        tens, ones = divmod(rest, 10)
        words = []
        if hundreds or padded:
            words += [DIGITS[hundreds], "trăm"]
        if tens > 1:
            words += [DIGITS[tens], "mươi"]
        elif tens == 1:
            words += ["mười"]
        elif ones and (hundreds or padded):
            words += ["lẻ"]
        if ones:
            words += ["mốt" if ones == 1 and tens > 1 else "lăm" if ones == 5 and tens else DIGITS[ones]]
        return " ".join(words)

    parts, index = [], 0
    scales = ("", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ")
    if number >= 10**18:
        return " ".join(DIGITS[int(x)] for x in str(number))
    original = number
    while number:
        number, remainder = divmod(number, 1000)
        if remainder:
            parts.append((group(remainder, padded=bool(number) and remainder < 100) + " " + scales[index]).strip())
        index += 1
    return " ".join(reversed(parts)) if original else "không"


def _roman(value):
    if not re.fullmatch(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", value) or not value:
        return None
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    return sum(-values[c] if i + 1 < len(value) and values[c] < values[value[i + 1]] else values[c] for i, c in enumerate(value))


def normalize(text, language="vi"):
    # A full separator line is layout; embedded arithmetic or emphasis is preserved.
    text = re.sub(r"(?m)^\s*(?:\*\*\*+|---+|___+)\s*$", "", text)
    if language != "vi":
        return text

    def spoken_date(match):
        day, month, year = map(int, match.groups())
        try:
            date(year, month, day)
        except ValueError:
            return match.group()
        prefix = "" if re.search(r"\bngày\s*$", match.string[:match.start()], re.IGNORECASE) else "ngày "
        return f"{prefix}{number_words(day)} tháng {number_words(month)} năm {number_words(year)}"

    text = re.sub(r"(?<![\w/])(\d{1,2})/(\d{1,2})/((?:19|20|21)\d{2})(?![\w/])", spoken_date, text)
    text = re.sub(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)\s*(?:đ|₫|VNĐ|VND)(?!\w)", lambda m: number_words(m[1].replace(".", "")) + " đồng", text)
    text = re.sub(r"(?<![\w.,])(\d+(?:,\d+)?)\s*%", lambda m: (number_words(m[1].split(",")[0]) + (" phẩy " + " ".join(DIGITS[int(x)] for x in m[1].split(",")[1]) if "," in m[1] else "") + " phần trăm"), text)
    text = re.sub(r"\b(Chương|chương|Hồi|hồi|Quyển|quyển|Tập|tập)\s+([IVXLCDM]+)\b", lambda m: m[1] + " " + number_words(_roman(m[2])) if _roman(m[2]) else m.group(), text)
    # A following sentence-ending dot is allowed; decimals, fractions, versions,
    # embedded IDs and partially normalized dates stay intact.
    text = re.sub(r"(?<![\w./-])(?<!\d,)(\d+)(?!\w|/|[.,]\d)", lambda m: number_words(m[1]), text)
    return text


def spoken_units(text, language="vi"):
    from .config import count_units

    return count_units(normalize(text, language), language)
