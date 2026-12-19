"""OpenReview source: rank accepted papers by mean reviewer score.

Works for ICLR, NeurIPS, ICML, and other venues that publish submissions,
official reviews, and decisions on OpenReview.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

from confcast.io_utils import content_value, ensure_dir, read_json, write_json
from confcast.openreview_client import OpenReviewClient
from confcast.paper import Paper
from confcast.sources.base import PaperSource

_RATING_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


def parse_rating(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _RATING_RE.search(str(value))
    if not match:
        return None
    return float(match.group(1))


def mean(values: Iterable[float]) -> float | None:
    nums = list(values)
    if not nums:
        return None
    return sum(nums) / len(nums)


class OpenReviewSource(PaperSource):
    name = "openreview"

    def __init__(self, config):
        super().__init__(config)
        options = config.source_options
        self.site = str(options.get("site") or "https://openreview.net").rstrip("/")
        self.client = OpenReviewClient(
            api_base=str(options.get("api_base") or "https://api2.openreview.net"),
            site=self.site,
            cache_dir=config.work_dir / "openreview",
        )
        self.cache_dir = ensure_dir(config.work_dir / "cache" / "openreview")

    def discover(self, force: bool = False) -> list[Paper]:
        cached_path = self.config.work_dir / "discovered_papers.json"
        if cached_path.exists() and not force:
            cached = read_json(cached_path, [])
            if cached:
                return [Paper.from_dict(item) for item in cached]

        options = self.config.source_options
        accept_labels = {label.lower() for label in options.get("accept_decisions") or ["Accept"]}
        accepted_venue_ids = list(options.get("accepted_venue_ids") or [options.get("venue_id")])
        submission_venue_id = options.get("submission_venue_id") or f"{options.get('venue_id')}/Submission"

        notes: list[dict[str, Any]] = []
        source_venue = None
        for venue_id in accepted_venue_ids:
            if not venue_id:
                continue
            venue_notes = self._fetch_venue_notes(str(venue_id), force=force)
            if venue_notes:
                notes = venue_notes
                source_venue = venue_id
                break

        require_decision = False
        if not notes:
            notes = self._fetch_venue_notes(str(submission_venue_id), force=force)
            source_venue = submission_venue_id
            require_decision = True

        papers = []
        for note in notes:
            paper = self._paper_from_note(note, accept_labels, require_decision=require_decision)
            if paper:
                paper.extra["source_venue_id"] = source_venue
                papers.append(paper)
        self._apply_rating_scale(papers)
        write_json(cached_path, [paper.to_dict() for paper in papers])
        write_json(self.config.work_dir / "accepted_papers.json", [paper.to_dict() for paper in papers])
        return papers

    def rank(self, papers: list[Paper]) -> list[Paper]:
        ranked = [paper for paper in papers if paper.score is not None]
        ranked.sort(
            key=lambda paper: (
                -float(paper.score or 0),
                -float(paper.extra.get("mean_confidence") or 0),
                paper.title.lower(),
                paper.id,
            )
        )
        return ranked

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        url = paper.pdf_url or f"{self.site}/pdf?id={paper.id}"
        self.client.download(url, dest)

    def close(self) -> None:
        self.client.close()

    def _fetch_venue_notes(self, venue_id: str, force: bool) -> list[dict[str, Any]]:
        safe = venue_id.replace("/", "_")
        venue_dir = ensure_dir(self.cache_dir / safe)
        index_path = venue_dir / "index.json"
        if index_path.exists() and not force:
            index = read_json(index_path, {})
            if index.get("complete"):
                notes = []
                for page_no in range(index.get("pages", 0)):
                    notes.extend(read_json(venue_dir / f"page_{page_no:04d}.json", []))
                return notes

        notes: list[dict[str, Any]] = []
        offset = 0
        page_size = 25
        page_no = 0
        if not force:
            while (venue_dir / f"page_{page_no:04d}.json").exists():
                cached = read_json(venue_dir / f"page_{page_no:04d}.json", [])
                notes.extend(cached)
                offset += len(cached)
                page_no += 1
                if len(cached) < page_size:
                    write_json(
                        index_path,
                        {"complete": True, "pages": page_no, "count": len(notes), "venue_id": venue_id},
                    )
                    return notes

        while True:
            payload = self.client.get_json(
                "/notes",
                {
                    "content.venueid": venue_id,
                    "details": "directReplies",
                    "limit": page_size,
                    "offset": offset,
                },
            )
            batch = payload.get("notes") or []
            write_json(venue_dir / f"page_{page_no:04d}.json", batch)
            notes.extend(batch)
            print(f"Fetched {venue_id}: {len(notes)} notes (page {page_no + 1})", flush=True)
            if len(batch) < page_size:
                break
            offset += page_size
            page_no += 1

        write_json(index_path, {"complete": True, "pages": page_no + 1, "count": len(notes), "venue_id": venue_id})
        return notes

    def _paper_from_note(
        self,
        note: dict[str, Any],
        accept_labels: set[str],
        require_decision: bool,
    ) -> Paper | None:
        options = self.config.source_options
        content = note.get("content") or {}
        replies = ((note.get("details") or {}).get("directReplies")) or []
        decision = self._decision_from_replies(replies)
        venue = str(content_value(content, "venue") or "")
        if require_decision:
            if not decision or decision.lower() not in accept_labels:
                return None
        elif decision and decision.lower() not in accept_labels and "accept" not in venue.lower():
            return None

        ratings = []
        confidences = []
        rating_fields = options.get("rating_fields") or ["rating"]
        review_suffix = options.get("review_invitation_suffix") or "Official_Review"
        for reply in replies:
            invitations = " ".join(reply.get("invitations") or [])
            if review_suffix not in invitations:
                continue
            reply_content = reply.get("content") or {}
            rating = None
            for field in rating_fields:
                rating = parse_rating(content_value(reply_content, field))
                if rating is not None:
                    break
            if rating is not None:
                ratings.append(rating)
            confidence = parse_rating(content_value(reply_content, "confidence"))
            if confidence is not None:
                confidences.append(confidence)

        forum_id = note.get("forum") or note.get("id")
        authors = content_value(content, "authors") or []
        if isinstance(authors, str):
            authors = [authors]
        keywords = content_value(content, "keywords") or []
        if isinstance(keywords, str):
            keywords = [part.strip() for part in keywords.split(";") if part.strip()]

        score = round(mean(ratings), 4) if ratings else None
        paper = Paper(
            id=str(forum_id),
            title=str(content_value(content, "title") or ""),
            authors=list(authors),
            abstract=str(content_value(content, "abstract") or ""),
            primary_area=str(content_value(content, "primary_area") or "General machine learning"),
            keywords=list(keywords),
            pdf_url=f"{self.site}/pdf?id={forum_id}",
            landing_url=f"{self.site}/forum?id={forum_id}",
            score=score,
            score_label="OpenReview mean score",
            score_scale_max=None,
            venue=venue,
            decision=decision or venue,
            extra={
                "forum_id": forum_id,
                "number": note.get("number"),
                "ratings": ratings,
                "mean_confidence": round(mean(confidences), 4) if confidences else None,
                "review_count": len(ratings),
            },
        )
        paper.set_review_scores(ratings)
        return paper

    def _apply_rating_scale(self, papers: list[Paper]) -> None:
        """Use one rating scale for the whole venue.

        `rating_scale_max` in `source_options` wins. Otherwise the scale is the
        smallest common ceiling (4, 5, 6, 10) at or above the highest rating
        seen anywhere, so one paper's low ratings never change the venue scale.
        """
        configured = self.config.source_options.get("rating_scale_max")
        if configured:
            scale = float(configured)
        else:
            highest = max((max(p.review_scores) for p in papers if p.review_scores), default=0.0)
            scale = next((float(c) for c in (4, 5, 6, 10) if highest <= c), float(highest))
        for paper in papers:
            paper.score_scale_max = scale or None

    def _decision_from_replies(self, replies: list[dict[str, Any]]) -> str | None:
        suffix = self.config.source_options.get("decision_invitation_suffix") or "Decision"
        for reply in replies:
            invitations = " ".join(reply.get("invitations") or [])
            if suffix not in invitations:
                continue
            decision = content_value(reply.get("content") or {}, "decision")
            if decision:
                return str(decision)
        return None
