"""Lightweight knowledge base loader and keyword retriever."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class KnowledgeService:
    """Loads structured business/course knowledge and retrieves relevant context."""

    def __init__(self, kb_path: str | Path | None = None) -> None:
        default_path = Path(__file__).resolve().parent.parent / "data" / "knowledge_base.json"
        self.kb_path = Path(kb_path) if kb_path else default_path
        self.data: dict[str, Any] = json.loads(self.kb_path.read_text(encoding="utf-8"))

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9]+", text.lower()))

    def retrieve_context(self, query: str, top_k: int = 3) -> str:
        """Return formatted knowledge snippets most relevant to the user's query."""
        query_tokens = self._tokenize(query)
        query_prefixes = {t[:4] for t in query_tokens if len(t) >= 4}
        org = self.data.get("organization", {})
        sections: list[str] = [
            f"Organization: {org.get('name', 'Codenixia')} ({org.get('location', '')}) — {org.get('summary', '')}"
        ]

        def _score_text(title_or_kw: str, body: str) -> int:
            high_tokens = self._tokenize(title_or_kw)
            body_tokens = self._tokenize(body)
            exact_high = len(query_tokens & high_tokens) * 3
            exact_body = len(query_tokens & body_tokens)
            prefix_hits = sum(1 for t in high_tokens | body_tokens if len(t) >= 4 and t[:4] in query_prefixes)
            return exact_high + exact_body + prefix_hits

        scored_items: list[tuple[int, str]] = []

        for item in self.data.get("offerings", []):
            high_text = " ".join([item.get("title", ""), item.get("category", ""), " ".join(item.get("keywords", []))])
            body_text = " ".join([item.get("audience", ""), " ".join(item.get("highlights", []))])
            score = _score_text(high_text, body_text)
            formatted = (
                f"[{item.get('category')}] {item.get('title')} "
                f"(Duration: {item.get('duration')}, Mode: {item.get('mode')}): "
                + "; ".join(item.get("highlights", []))
            )
            scored_items.append((score, formatted))

        for faq in self.data.get("faqs", []):
            high_text = " ".join([faq.get("question", ""), " ".join(faq.get("keywords", []))])
            score = _score_text(high_text, faq.get("answer", ""))
            formatted = f"[FAQ] Q: {faq.get('question')} A: {faq.get('answer')}"
            scored_items.append((score, formatted))

        scored_items.sort(key=lambda pair: pair[0], reverse=True)
        selected = [text for score, text in scored_items[:top_k] if score > 0]

        if not selected:
            selected = [text for _, text in scored_items[:2]]

        sections.extend(selected)
        return "\n".join(sections)
