from typing import Dict, List, Optional

from pydantic import BaseModel


class FieldInfo(BaseModel):
    value: Optional[str] = None
    confidence: Optional[float] = None
    status: str = "no_detectado"      # ok | revisar | no_detectado
    note: Optional[str] = None


class ExtractionResult(BaseModel):
    fields: Dict[str, Optional[str]]
    details: Dict[str, FieldInfo]
    confidence: float
    requires_review: bool
    warnings: List[str]
    raw_text: str
    engine: str = ""
