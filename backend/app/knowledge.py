"""Synthetic fixtures: policy parsing (one chunk per section) and seed data."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from .config import DATA_DIR

MAX_CHUNK_CHARS = 3000  # stays well under the reranker's 1024-token input limit


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    version: str
    title: str
    section: str
    section_title: str
    page: int
    source_file: str
    issuing_office: str
    category: str
    effective_from: str
    effective_to: str
    supersedes: str
    tags: tuple[str, ...]
    routes_to: tuple[str, ...]
    requires: tuple[str, ...]
    text: str
    keywords: tuple[str, ...] = ()  # how students might phrase it; indexed, never quoted

    def active_on(self, day: date) -> bool:
        return self.effective_from <= day.isoformat() <= self.effective_to

    def to_dict(self) -> dict:
        data = asdict(self)
        for key in ("tags", "routes_to", "requires", "keywords"):
            data[key] = list(data[key])
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Chunk":
        data = dict(data)
        for key in ("tags", "routes_to", "requires", "keywords"):
            data[key] = tuple(data.get(key) or ())
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


def _directives(line: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in line.removeprefix("<!--").removesuffix("-->").split("|"):
        key, _, value = part.partition(":")
        out[key.strip()] = [v.strip() for v in value.split(",") if v.strip()]
    return out


def parse_policy(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    _, front, body = raw.split("---\n", 2)
    meta = yaml.safe_load(front)
    if not meta.get("synthetic"):
        raise ValueError(f"{path.name}: only documents marked synthetic: true may be ingested")

    chunks: list[Chunk] = []
    page = 1
    current: dict | None = None

    def flush() -> None:
        if current is None:
            return
        text = "\n".join(current["lines"]).strip()
        if len(text) > MAX_CHUNK_CHARS:
            raise ValueError(f"{path.name} section {current['section']} is too long; split it")
        chunks.append(
            Chunk(
                id=f"{meta['doc_id']}@{meta['version']}#{current['section']}",
                doc_id=meta["doc_id"],
                version=str(meta["version"]),
                title=meta["title"],
                section=current["section"],
                section_title=current["title"],
                page=current["page"],
                source_file=path.name,
                issuing_office=meta["issuing_office"],
                category=meta["category"],
                effective_from=str(meta["effective_from"]),
                effective_to=str(meta["effective_to"]),
                supersedes=meta.get("supersedes", "") or "",
                tags=tuple(current["meta"].get("tags", [])),
                routes_to=tuple(current["meta"].get("routes_to", [])),
                requires=tuple(current["meta"].get("requires", [])),
                text=text,
                keywords=tuple(current["meta"].get("keywords", [])),
            )
        )

    for line in body.splitlines():
        page_marker = re.match(r"<!--\s*page:\s*(\d+)\s*-->", line)
        heading = re.match(r"##\s+(\d+)\.\s+(.+)", line)
        if page_marker:
            page = int(page_marker.group(1))
        elif heading:
            flush()
            current = {"section": heading[1], "title": heading[2].strip(), "page": page, "meta": {}, "lines": []}
        elif current is not None and line.startswith("<!--"):
            current["meta"].update(_directives(line))
        elif current is not None:
            current["lines"].append(line)
    flush()
    return chunks


@lru_cache
def load_chunks() -> tuple[Chunk, ...]:
    chunks = [c for p in sorted((DATA_DIR / "policies").rglob("*.md")) for c in parse_policy(p)]
    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate chunk ids in data/policies")
    return tuple(chunks)


def _yaml(name: str) -> dict:
    return yaml.safe_load((DATA_DIR / "seed" / name).read_text(encoding="utf-8"))


@lru_cache
def campus() -> dict:
    return _yaml("campus.yaml")


@lru_cache
def students() -> dict[str, dict]:
    return {s["id"]: s for s in _yaml("students.yaml")["students"]}


def sample_requests() -> list[dict]:
    return _yaml("sample_requests.yaml")["requests"]


def departments_by_category() -> dict[str, dict]:
    return {d["category"]: d for d in campus()["departments"]}


def hostel_buildings() -> list[str]:
    return [b for b in campus()["buildings"] if b.startswith("Hostel")]
