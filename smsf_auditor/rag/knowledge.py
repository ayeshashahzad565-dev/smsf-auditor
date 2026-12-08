"""Retrieval over legislation, ATO guidance and auditing standards.

Default backend is BM25, implemented here with no dependencies. Legal retrieval leans on
exact tokens ("s66", "13.18AA", "4.09"), which keyword ranking handles well. Set
RAG_BACKEND=chroma to add vector search (requires ``chromadb``); results from both are
then merged.

Citations come first from an exact match on the provision a rule tests, then from
ranked search, so a finding about SISA s66 always cites s66.
"""
from __future__ import annotations

import logging
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..config import get_settings

logger = logging.getLogger(__name__)

STOPWORDS = set("a an and are as at be by for from has have in is it its of on or that the to was were will with "
                "must not may can this which any other".split())


@dataclass
class Passage:
    id: str
    reference: str
    title: str
    text: str
    source: str
    tags: list[str] = field(default_factory=list)
    origin: str = "seed"  # seed | uploaded
    related: list[str] = field(default_factory=list)  # provisions this guidance explains

    def as_citation(self, score: float | None = None) -> dict:
        return {"id": self.id, "reference": self.reference, "title": self.title, "source": self.source,
                "text": self.text, "origin": self.origin, "score": round(score, 3) if score is not None else None}


def tokenize(text: str) -> list[str]:
    text = text.lower()
    # Normalise "s 66", "section 66" and "reg 4.09" to single tokens.
    text = re.sub(r"\b(?:section|sec|s)\.?\s*(\d+[a-z]*)", r"s\1", text)
    text = re.sub(r"\b(?:regulation|reg|r)\.?\s*(\d+\.\d+[a-z]*)", r"reg\1", text)
    tokens = re.findall(r"[a-z]+\d*[a-z]*|\d+(?:\.\d+)*[a-z]*", text)
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


def parse_markdown(path: Path, origin: str = "seed") -> list[Passage]:
    passages = []
    blocks = re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    for i, block in enumerate(blocks):
        lines = block.strip().splitlines()
        title = lines[0].strip()
        meta, body = {}, []
        for line in lines[1:]:
            m = re.match(r"^(reference|source|tags|related):\s*(.+)$", line.strip())
            if m and not body:
                meta[m.group(1)] = m.group(2).strip()
            elif line.strip() or body:
                body.append(line)
        passages.append(Passage(
            id=f"{path.stem}-{i}", reference=meta.get("reference", title), title=title,
            text="\n".join(body).strip(), source=meta.get("source", path.name),
            tags=[t.strip() for t in meta.get("tags", "").split(",") if t.strip()], origin=origin,
            related=[r.strip() for r in meta.get("related", "").split(";") if r.strip()]))
    return passages


def chunk_text(text: str, reference: str, source: str, id_prefix: str, size: int = 1200) -> list[Passage]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, buf = [], ""
    for p in paras:
        if buf and len(buf) + len(p) > size:
            chunks.append(buf)
            buf = ""
        buf = f"{buf}\n\n{p}" if buf else p
    if buf:
        chunks.append(buf)
    return [Passage(id=f"{id_prefix}-{i}", reference=reference, title=f"{reference} (part {i + 1})",
                    text=c, source=source, origin="uploaded") for i, c in enumerate(chunks)]


def ref_keys(reference: str) -> tuple[str | None, set[str]]:
    """('sisa', {'66'}), ('sisr', {'13.12', '13.13', '13.14'}), ('asa', {'500', '580'}), ...

    The act prefix must agree for two references to match, so "ASA 500" never matches
    "ITAA 1997 s295-550". Section ranges ("s82-85") are expanded for SISA only.
    """
    low = reference.lower()
    if "sisr" in low or re.search(r"\breg\b", low):
        act = "sisr"
    elif "sisa" in low or re.match(r"^\s*s\d", low):
        act = "sisa"
    else:
        m = re.match(r"^\s*([a-z]+)", low)
        act = m.group(1) if m else None
    body = re.sub(r"\b(19|20)\d{2}\b", " ", low) if act not in {"sisa", "sisr"} else low  # drop years
    nums: set[str] = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?[a-z]*(?:\(\d+[a-z]*\))?)(?:\s*-\s*(\d+))?", body):
        first, last = m.group(1), m.group(2)
        if last and first.isdigit() and act == "sisa" and int(last) - int(first) <= 10:
            nums.update(str(n) for n in range(int(first), int(last) + 1))
        else:
            nums.add(first)
            if last:
                nums.add(last)
    return act, nums


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.tf = [Counter(d) for d in docs]
        self.avgdl = sum(map(len, docs)) / max(len(docs), 1)
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, doc in zip(self.tf, self.docs):
            s, dl = 0.0, len(doc)
            for t in query:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            out.append(s)
        return out


class KnowledgeBase:
    def __init__(self, knowledge_dir: Path, upload_dir: Path, backend: str = "bm25", chroma_dir: Path | None = None):
        self.knowledge_dir, self.upload_dir = knowledge_dir, upload_dir
        self.backend, self.chroma_dir = backend, chroma_dir
        self._lock = threading.Lock()
        self.reload()

    def reload(self) -> None:
        with self._lock:
            passages: list[Passage] = []
            for path in sorted(self.knowledge_dir.glob("*.md")):
                if path.name.lower() != "readme.md":
                    passages.extend(parse_markdown(path))
            if self.upload_dir.exists():
                for path in sorted(self.upload_dir.glob("*.md")):
                    passages.extend(parse_markdown(path, origin="uploaded"))
                for path in sorted(self.upload_dir.glob("*.txt")):
                    ref = path.stem.replace("_", " ")
                    passages.extend(chunk_text(path.read_text(encoding="utf-8"), ref, path.name, path.stem))
            self.passages = passages
            self._index = BM25([tokenize(f"{p.reference} {p.title} {' '.join(p.tags)} {p.text}") for p in passages])
            self._chroma = self._build_chroma() if self.backend == "chroma" else None

    def _build_chroma(self):
        try:
            import chromadb
        except ImportError:
            logger.warning("RAG_BACKEND=chroma but chromadb is not installed; using BM25 only.")
            return None
        client = chromadb.PersistentClient(path=str(self.chroma_dir))
        col = client.get_or_create_collection("smsf_knowledge")
        existing = set(col.get()["ids"])
        new = [p for p in self.passages if p.id not in existing]
        if new:
            col.add(ids=[p.id for p in new], documents=[f"{p.title}\n{p.text}" for p in new],
                    metadatas=[{"reference": p.reference} for p in new])
        return col

    def by_reference(self, reference: str) -> list[Passage]:
        """Passages whose reference covers ``reference`` (e.g. 'SISA s66', 'SISR reg 13.14')."""
        act, nums = ref_keys(reference)
        if not nums:
            return []
        direct, linked = [], []
        for p in self.passages:
            p_act, p_nums = ref_keys(p.reference)
            if act == p_act and nums & p_nums and (nums <= p_nums or len(nums) == 1):
                direct.append(p)
            elif any(act == ra and nums <= rn for ra, rn in map(ref_keys, p.related)):
                linked.append(p)
        return direct + linked

    def search(self, query: str, k: int = 5) -> list[dict]:
        q = tokenize(query)
        scored = sorted(zip(self._index.scores(q), self.passages), key=lambda x: -x[0])
        results = {p.id: (s, p) for s, p in scored[:k] if s > 0}
        if self._chroma is not None:
            hits = self._chroma.query(query_texts=[query], n_results=k)
            by_id = {p.id: p for p in self.passages}
            for pid, dist in zip(hits["ids"][0], hits["distances"][0]):
                if pid in by_id and pid not in results:
                    results[pid] = (1 / (1 + dist), by_id[pid])
        ranked = sorted(results.values(), key=lambda x: -x[0])[:k]
        return [p.as_citation(s) for s, p in ranked]

    def citations_for(self, provisions: str | None, query: str, k: int = 3) -> list[dict]:
        """The tested provisions and the guidance linked to them; ranked search only when none match.

        Deterministic linkage keeps citations relevant: keyword search over a finding's
        wording tends to surface passages that share vocabulary but not subject matter.
        """
        out, seen = [], set()
        for ref in re.split(r";\s*", provisions or ""):
            for p in self.by_reference(ref) if ref.strip() else []:
                if p.id not in seen:
                    out.append(p.as_citation())
                    seen.add(p.id)
        if out:
            return out[: max(k, 4)]
        return [c for c in self.search(query, k=k) if c["score"]]

    def add_document(self, filename: str, text: str) -> int:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(filename).stem)[:80]
        suffix = ".md" if filename.lower().endswith(".md") and "\n## " in f"\n{text}" else ".txt"
        (self.upload_dir / f"{stem}{suffix}").write_text(text, encoding="utf-8")
        before = len(self.passages)
        self.reload()
        return len(self.passages) - before


_kb: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        s = get_settings()
        _kb = KnowledgeBase(s.knowledge_dir, s.storage_dir / "knowledge", s.rag_backend, s.chroma_dir)
    return _kb
