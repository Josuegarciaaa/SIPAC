from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class Item:
    """Normalized patrol intelligence item collected from a source."""

    uid: str
    source: str
    title: str
    url: str
    summary: str = ""
    published: str = ""
    cvss: float = 0.0
    cve: str = ""
    ransomware: bool = False
    tags: List[str] = field(default_factory=list)
    score: int = 0
    image: str = ""
    publisher: str = ""
    axis: str = ""
    place: str = ""
    scope: str = ""
    criteria: List[str] = field(default_factory=list)
    breakdown: Dict[str, int] = field(default_factory=dict)
    matched: List[str] = field(default_factory=list)
    ai_reason: str = ""
    wa_brief: str = ""
    ai_evaluated: bool = False

    @property
    def text(self) -> str:
        return f"{self.title} {self.summary} {' '.join(self.tags)}".lower()
