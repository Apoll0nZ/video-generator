"""Shared Actions-side pronunciation rules matching the Lambda video builder."""
import csv
import re
import unicodedata
from pathlib import Path

SCALE_READINGS = {
    "12": "じゅうにぶんのいち", "24": "にじゅうよんぶんのいち",
    "35": "さんじゅうごぶんのいち", "48": "よんじゅうはちぶんのいち",
    "60": "ろくじゅうぶんのいち", "72": "ななじゅうにぶんのいち",
    "100": "ひゃくぶんのいち", "144": "ひゃくよんじゅうよんぶんのいち",
    "200": "にひゃくぶんのいち",
}


def load_dictionary(path=None):
    path = Path(path or "data/product_pronunciation_dictionary_complete.csv")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {row["surface"]: row["pronunciation"] for row in csv.DictReader(file) if row.get("surface") and row.get("pronunciation")}


def _normalize(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).upper()


def speech_text(value, dictionary):
    text = unicodedata.normalize("NFKC", str(value or ""))
    patterns = []
    for surface, pronunciation in sorted(dictionary.items(), key=lambda item: len(item[0]), reverse=True):
        surface = unicodedata.normalize("NFKC", surface).strip()
        if len(surface) < 2:
            continue
        escaped = re.escape(surface)
        pattern = rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])" if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+\-/]*", surface) else escaped
        patterns.append((pattern, pronunciation))
    if patterns:
        combined = re.compile("|".join(f"(?P<d{i}>{pattern})" for i, (pattern, _) in enumerate(patterns)), re.IGNORECASE)
        text = combined.sub(lambda match: dict((f"d{i}", pronunciation) for i, (_, pronunciation) in enumerate(patterns))[match.lastgroup], text)
    for denominator, pronunciation in sorted(SCALE_READINGS.items(), key=lambda item: len(item[0]), reverse=True):
        text = re.sub(rf"(?<![A-Za-z0-9])1\s*/\s*{denominator}(?![A-Za-z0-9])", pronunciation, text)
    for old, new in {
        "イチブンノイチヨンジュウヨン": "ひゃくよんじゅうよんぶんのいち",
        "イチブンノジュウニ": "じゅうにぶんのいち", "イチブンノニジュウヨン": "にじゅうよんぶんのいち",
        "イチブンノサンジュウゴ": "さんじゅうごぶんのいち", "イチブンノヨンジュウハチ": "よんじゅうはちぶんのいち",
        "イチブンノロクジュウ": "ろくじゅうぶんのいち", "イチブンノナナジュウニ": "ななじゅうにぶんのいち",
        "イチブンノヒャク": "ひゃくぶんのいち", "イチブンノヒャクヨンジュウヨン": "ひゃくよんじゅうよんぶんのいち",
        "イチブンノニヒャク": "にひゃくぶんのいち",
    }.items():
        text = text.replace(old, new)
    for pattern, replacement in (
        (r"サンマルエフエム|サーティーエムエフ", "サーティーミニッツファンタジー"),
        (r"サーティーミリメートル", "サーティーミニッツミッションズ"),
        (r"サーティーエムピー", "サーティーミニッツプリファレンス"),
        (r"イービー\s+(?=エグザビースト)", ""),
        (r"(?<![A-Za-z0-9])EB(?![A-Za-z0-9])|イービー", "エグザビースト"),
        (r"ガン\s*פלא", "ガンプラ"),
        (r"BEYOND\s+GLOBAL", "ビヨンドグローバル"),
        (r"STRIKE\s+FREEDOM", "ストライクフリーダム"),
        (r"INFINITE\s+JUSTICE", "インフィニットジャスティス"),
        (r"30\s*MINUTES\s*SISTERS", "サーティーミニッツシスターズ"),
        (r"30\s*MINUTES\s*MISSIONS", "サーティーミニッツミッションズ"),
        (r"30\s*MINUTES\s*FANTASY", "サーティーミニッツファンタジー"),
        (r"30\s*MINUTES\s*PREFERENCE", "サーティーミニッツプリファレンス"),
        (r"(?<![A-Za-z0-9])SEED(?![A-Za-z0-9])", "シード"),
        (r"(?<![A-Za-z0-9])DESTINY(?![A-Za-z0-9])", "デスティニー"),
        (r"(?<![A-Za-z0-9])FREEDOM(?![A-Za-z0-9])", "フリーダム"),
        (r"(?<![A-Za-z0-9])ASTRAY(?![A-Za-z0-9])", "アストレイ"),
        (r"(?<![A-Za-z0-9])JUSTICE(?![A-Za-z0-9])", "ジャスティス"),
        (r"(?<![A-Za-z0-9])STRIKE(?![A-Za-z0-9])", "ストライク"),
    ):
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def reading_for(name, database_reading, dictionary):
    reading = dictionary.get(name)
    if not reading:
        reading = next((value for surface, value in dictionary.items() if _normalize(surface) == _normalize(name)), None)
    reading = speech_text(reading or database_reading or name, dictionary)
    reading = re.sub(r"RX\s*[-ｰー]?\s*78", "アールエックス ななじゅうはち", reading, flags=re.I)
    reading = re.sub(r"アールエックス\s+ななじゅうはち\s*[-ｰー]\s*2\b", "アールエックス ななじゅうはち の に", reading)
    return reading


def narration(name, price, description, dictionary):
    price_text = f"価格は{price:,}円です。" if price is not None else "価格は不明です。"
    text = f"{speech_text(name, dictionary)}、{price_text}"
    return text + (f" {speech_text(description, dictionary)}" if description else "")
