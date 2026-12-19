from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import fitz

from confcast.config import ConferenceConfig
from confcast.io_utils import ensure_dir, read_json, write_json
from confcast.paper import Paper
from confcast.sources import get_source

SECTION_PATTERNS = [
    ("abstract", re.compile(r"^\s*abstract\s*$", re.I)),
    ("introduction", re.compile(r"^\s*(\d+\.?\s+)?introduction\s*$", re.I)),
    ("related", re.compile(r"^\s*(\d+\.?\s+)?related work\s*$", re.I)),
    ("method", re.compile(r"^\s*(\d+\.?\s+)?(method|methods|approach|model|methodology|our approach)\s*$", re.I)),
    ("experiments", re.compile(r"^\s*(\d+\.?\s+)?(experiment|experiments|evaluation|experimental setup)\s*$", re.I)),
    ("results", re.compile(r"^\s*(\d+\.?\s+)?(result|results|analysis|main results)\s*$", re.I)),
    ("conclusion", re.compile(r"^\s*(\d+\.?\s+)?(conclusion|conclusions|discussion|limitations)\s*$", re.I)),
]

CAPTION_RE = re.compile(r"^(figure|fig\.)\s*\d+\s*[:.]", re.I)


def run_extract(config: ConferenceConfig, force: bool = False) -> None:
    papers = read_json(config.work_dir / "selected_papers.json", [])
    if not papers:
        raise SystemExit("No selected papers found. Run `confcast fetch` first.")
    source = get_source(config.source)(config)
    try:
        for paper in papers:
            extracted = extract_paper(config, source, paper, force=force)
            if extracted.get("authors"):
                paper["authors"] = extracted["authors"]
        write_json(config.work_dir / "selected_papers.json", papers)
    finally:
        source.close()


def extract_paper(config: ConferenceConfig, source: Any, paper: dict[str, Any], force: bool = False) -> dict[str, Any]:
    paper_dir = ensure_dir(config.work_dir / "papers" / paper["id"])
    pdf_path = paper_dir / "paper.pdf"
    extract_path = paper_dir / "extract.json"
    if extract_path.exists() and pdf_path.exists() and not force:
        print(f"Extract cached: {paper['title']}", flush=True)
        return read_json(extract_path)

    print(f"Downloading PDF: {paper['title']}", flush=True)
    source.download_pdf(Paper.from_dict(paper), pdf_path)
    doc = fitz.open(pdf_path)
    try:
        text = "\n".join(page.get_text("text") for page in doc)
        sections = split_sections(text, paper.get("abstract") or "")
        authors = paper.get("authors") or authors_from_pdf(doc, paper.get("title") or "")
        if not authors or authors == ["Anonymous authors"]:
            recovered = authors_from_pdf(doc, paper.get("title") or "")
            authors = recovered or ["Anonymous authors"]
        figure_dir = ensure_dir(paper_dir / "figures")
        if force:
            for stale in figure_dir.glob("*.png"):
                stale.unlink()
        figures = extract_figures(doc, figure_dir)
    finally:
        doc.close()

    payload = {
        "id": paper["id"],
        "title": paper["title"],
        "authors": authors,
        "sections": sections,
        "figures": figures,
        "char_count": len(text),
    }
    write_json(extract_path, payload)
    # Keep the selected paper record aligned with recovered authors.
    paper["authors"] = authors
    print(f"  sections={list(sections)} figures={len(figures)} authors={len(authors)}", flush=True)
    return payload


def split_sections(text: str, abstract: str) -> dict[str, str]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    current = "preamble"
    buckets: dict[str, list[str]] = {current: []}
    for line in lines:
        matched = None
        if len(line) < 80:
            for name, pattern in SECTION_PATTERNS:
                if pattern.match(line):
                    matched = name
                    break
        if matched:
            current = matched
            buckets.setdefault(current, [])
            continue
        buckets.setdefault(current, []).append(line)

    sections = {name: clean_paragraph(" ".join(parts)) for name, parts in buckets.items() if parts}
    if abstract:
        sections["abstract"] = clean_paragraph(abstract)
    elif "abstract" not in sections and "preamble" in sections:
        sections["abstract"] = sections["preamble"][:1800]
    return sections


def tidy_caption(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    # PDF small-caps often arrive as spaced letters: "D ECODING T RUST".
    text = re.sub(r"\b(?:[A-Z]\s+){1,}[A-Z]{2,}\b", lambda match: match.group(0).replace(" ", ""), text)
    text = text.replace(" -", "-").replace("- ", "-")
    return text


def clean_paragraph(text: str) -> str:
    text = text.replace("\u00ad", "")
    text = re.sub(r"(\w)-\s+(\w)", r"\1\2", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def authors_from_pdf(doc: fitz.Document, title: str) -> list[str]:
    if doc.page_count == 0:
        return []
    lines = [re.sub(r"\s+", " ", line).strip() for line in doc[0].get_text("text").splitlines()]
    lines = [line for line in lines if line]
    title_tokens = set(re.findall(r"[A-Za-z]+", title.lower()))
    authors: list[str] = []
    started = False
    for line in lines[:40]:
        lower = line.lower()
        if lower.startswith("abstract"):
            break
        if "under review" in lower or "conference paper" in lower or lower.startswith("arxiv"):
            continue
        line_tokens = set(re.findall(r"[A-Za-z]+", lower))
        if title_tokens and len(line_tokens & title_tokens) >= max(2, len(title_tokens) // 3):
            started = True
            continue
        if not started:
            continue
        if "@" in line or "university" in lower or "institute" in lower or "department" in lower:
            continue
        if len(line) > 180:
            continue
        # Author lines are usually comma-separated names, sometimes with markers.
        cleaned = re.sub(r"[\d\*†‡]+", "", line).strip(" ,")
        if cleaned and re.search(r"[A-Za-z]", cleaned):
            parts = [part.strip() for part in re.split(r",| and ", cleaned) if part.strip()]
            if 1 <= len(parts) <= 12 and all(len(part.split()) <= 5 for part in parts):
                authors.extend(parts)
                if len(authors) >= 2:
                    break
    # Drop obvious non-names.
    filtered = []
    for author in authors:
        if author.lower() in {"anonymous", "anonymous authors"}:
            continue
        if len(author) < 3:
            continue
        filtered.append(author)
    return filtered[:16]


def extract_figures(doc: fitz.Document, out_dir: Path) -> list[dict[str, Any]]:
    figures: list[dict[str, Any]] = []
    for page_index, page in enumerate(doc):
        captions = _caption_blocks(page)
        visual_boxes = _visual_boxes(page)
        for caption_box, caption in captions:
            clip = _figure_clip(page, caption_box, visual_boxes)
            if clip is None or clip.width < 80 or clip.height < 60:
                continue
            pix = page.get_pixmap(matrix=fitz.Matrix(2.2, 2.2), clip=clip, alpha=False)
            if pix.width < 120 or pix.height < 80:
                continue
            figure_id = f"p{page_index + 1}_{len(figures) + 1}"
            path = out_dir / f"{figure_id}.png"
            pix.save(path)
            figures.append(
                {
                    "id": figure_id,
                    "page": page_index + 1,
                    "caption": caption[:400],
                    "path": str(path),
                    "width": pix.width,
                    "height": pix.height,
                    "area": pix.width * pix.height,
                }
            )
        if len(figures) >= 8:
            break

    if len(figures) < 2:
        figures.extend(_fallback_image_figures(doc, out_dir, start=len(figures)))

    # Keep document order so the walkthrough uses an early paper figure.
    kept = figures[:6]
    for item in kept:
        item.pop("area", None)
    return kept


def _caption_blocks(page: fitz.Page) -> list[tuple[fitz.Rect, str]]:
    captions = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        text = " ".join(
            span.get("text", "")
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        )
        text = tidy_caption(text)
        if CAPTION_RE.match(text):
            captions.append((fitz.Rect(block["bbox"]), text))
    return captions


def _visual_boxes(page: fitz.Page) -> list[fitz.Rect]:
    boxes: list[fitz.Rect] = []
    data = page.get_text("dict")
    for block in data.get("blocks", []):
        if block.get("type") == 1:
            boxes.append(fitz.Rect(block["bbox"]))
    try:
        drawings = page.get_drawings()
    except Exception:
        drawings = []
    for drawing in drawings:
        rect = drawing.get("rect")
        if rect and rect.width > 20 and rect.height > 20:
            boxes.append(fitz.Rect(rect))
    return boxes


def _figure_clip(page: fitz.Page, caption_box: fitz.Rect, visual_boxes: list[fitz.Rect]) -> fitz.Rect | None:
    page_rect = page.rect
    search_top = max(page_rect.y0 + 28, caption_box.y0 - page_rect.height * 0.48)
    region = fitz.Rect(page_rect.x0 + 28, search_top, page_rect.x1 - 28, caption_box.y0 - 2)
    hits = [box for box in visual_boxes if box.intersects(region) and box.y1 <= caption_box.y0 + 4]
    if hits:
        clip = hits[0]
        for box in hits[1:]:
            clip |= box
        clip = fitz.Rect(
            max(page_rect.x0 + 18, clip.x0 - 6),
            max(page_rect.y0 + 18, clip.y0 - 6),
            min(page_rect.x1 - 18, clip.x1 + 6),
            min(caption_box.y0 - 2, clip.y1 + 4),
        )
    else:
        clip = region
    if clip.height < 50 or clip.width < 50:
        return None
    return clip


def _fallback_image_figures(doc: fitz.Document, out_dir: Path, start: int) -> list[dict[str, Any]]:
    figures = []
    for page_index, page in enumerate(doc):
        for image_index, image in enumerate(page.get_images(full=True)):
            xref = image[0]
            try:
                pix = fitz.Pixmap(doc, xref)
            except Exception:
                continue
            if pix.width < 180 or pix.height < 120:
                continue
            if pix.n >= 5:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            figure_id = f"img{page_index + 1}_{image_index + 1}"
            path = out_dir / f"{figure_id}.png"
            pix.save(path)
            figures.append(
                {
                    "id": figure_id,
                    "page": page_index + 1,
                    "caption": f"Visual from page {page_index + 1} of the paper.",
                    "path": str(path),
                    "width": pix.width,
                    "height": pix.height,
                    "area": pix.width * pix.height,
                }
            )
            if start + len(figures) >= 4:
                return figures
    return figures
