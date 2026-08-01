from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class OutputMode(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    CHART = "chart"
    AUDIO = "audio"
    VIDEO = "video"


@dataclass
class Attachment:
    attachment_id: str
    name: str
    path: str
    mime_type: str
    size: int = 0
    sha256: str = ""
    url: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Attachment":
        return cls(
            attachment_id=str(data.get("attachment_id") or data.get("id") or ""),
            name=str(data.get("name") or "image"),
            path=str(data.get("path") or ""),
            mime_type=str(data.get("mime_type") or data.get("mime") or "application/octet-stream"),
            size=int(data.get("size") or 0),
            sha256=str(data.get("sha256") or ""),
            url=str(data.get("url") or ""),
        )


@dataclass
class EvidenceItem:
    evidence_id: str
    modality: str
    source_type: str
    source: str
    text: str = ""
    url: str = ""
    score: float = 0.0
    heading_path: str = ""
    image_path: str = ""
    parent_chunk_id: str = ""
    provenance: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_hit(cls, hit: dict[str, Any], index: int) -> "EvidenceItem":
        source_type = str(hit.get("source_type") or "kb").lower()
        modality = "image" if source_type == "image" or hit.get("modality") == "image" else "text"
        score = hit.get("rerank_score", hit.get("rrf_score", hit.get("score", 0)))
        try:
            score_f = float(score or 0)
        except (TypeError, ValueError):
            score_f = 0.0
        return cls(
            evidence_id=str(hit.get("image_id") or hit.get("chunk_id") or hit.get("id") or f"e{index}"),
            modality=modality,
            source_type=source_type,
            source=str(hit.get("source") or hit.get("url") or ""),
            text=str(hit.get("caption") or hit.get("text") or ""),
            url=str(hit.get("image_url") or hit.get("url") or ""),
            score=score_f,
            heading_path=str(hit.get("heading_path") or ""),
            image_path=str(hit.get("image_path") or ""),
            parent_chunk_id=str(hit.get("parent_chunk_id") or ""),
            provenance={"raw_hit": dict(hit)},
        )

    def to_hit(self) -> dict[str, Any]:
        raw = dict(self.provenance.get("raw_hit") or {})
        raw.update(
            {
                "source_type": self.source_type,
                "modality": self.modality,
                "source": self.source,
                "text": self.text,
                "heading_path": self.heading_path,
            }
        )
        if self.url:
            raw.setdefault("url", self.url)
        if self.image_path:
            raw["image_path"] = self.image_path
        return raw


@dataclass
class Artifact:
    artifact_id: str
    type: str
    status: str
    title: str
    url: str = ""
    mime_type: str = ""
    source: str = ""
    provider: str = ""
    job_id: str = ""
    message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RequestContext:
    request_id: str
    user_id: str
    session_id: str | None
    query: str
    attachments: list[Attachment] = field(default_factory=list)
    output_modes: set[OutputMode] = field(default_factory=lambda: {OutputMode.TEXT})
    image_observations: list[dict[str, Any]] = field(default_factory=list)
    enriched_query: str = ""
    retrieval_debug: dict[str, Any] = field(default_factory=dict)
    evidence: list[EvidenceItem] = field(default_factory=list)
    answer: str = ""
    artifacts: list[Artifact] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def artifact_dicts(self) -> list[dict[str, Any]]:
        return [a.to_dict() for a in self.artifacts]
