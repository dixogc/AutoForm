from dataclasses import dataclass


@dataclass
class OcrLine:
    text: str
    score: float  # 0..1
