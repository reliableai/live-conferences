from __future__ import annotations

import re
from typing import Any

from confcast.config import ConferenceConfig
from confcast.io_utils import ensure_dir, read_json, write_json
from confcast.llm import complete_json, llm_available

SLIDE_PLAN = [
    ("title", "Title & Hook"),
    ("problem", "The Problem"),
    ("method", "Key Idea"),
    ("figure", "Figure Walkthrough"),
    ("results", "Results"),
    ("takeaway", "Takeaway"),
]

CONTRIBUTION_RE = re.compile(
    r"\b(we (introduce|propose|present|develop|design|show|revisit|implement)|"
    r"this (paper|work) (introduces|proposes|presents)|our (method|approach|framework|model))\b",
    re.I,
)
PROBLEM_RE = re.compile(
    r"\b(however|challenge|limitation|fail|problem|gap|bottleneck|difficult|cannot|struggle)\b",
    re.I,
)
RESULT_RE = re.compile(
    r"\b(outperform|achieve|improve|state-of-the-art|sota|higher|fewer|reduce|faster|accuracy|benchmark)\b",
    re.I,
)


def run_script(config: ConferenceConfig, force: bool = False) -> None:
    papers = read_json(config.work_dir / "selected_papers.json", [])
    if not papers:
        raise SystemExit("No selected papers found. Run `confcast fetch` first.")
    for paper in papers:
        build_script(config, paper, force=force)


def build_script(config: ConferenceConfig, paper: dict[str, Any], force: bool = False) -> dict[str, Any]:
    paper_dir = ensure_dir(config.work_dir / "papers" / paper["id"])
    script_path = paper_dir / "script.json"
    if script_path.exists() and not force:
        print(f"Script cached: {paper['title']}", flush=True)
        return read_json(script_path)

    extracted = read_json(paper_dir / "extract.json", {})
    payload = None
    source = "extractive"
    if llm_available():
        payload = _llm_script(config, paper, extracted)
        if payload:
            source = "llm"
    if not payload:
        payload = extractive_script(config, paper, extracted)
        source = "extractive"

    payload["id"] = paper["id"]
    payload["source"] = source
    payload["word_count"] = word_count(payload.get("narration") or "")
    write_json(script_path, payload)
    write_json(paper_dir / "slides.json", payload.get("slides") or [])
    print(
        f"Script ({source}, {payload['word_count']} words): {paper['title']}",
        flush=True,
    )
    return payload


def extractive_script(config: ConferenceConfig, paper: dict[str, Any], extracted: dict[str, Any]) -> dict[str, Any]:
    sections = extracted.get("sections") or {}
    figures = extracted.get("figures") or []
    abstract = sections.get("abstract") or paper.get("abstract") or ""
    intro = sections.get("introduction") or abstract
    method = sections.get("method") or sections.get("introduction") or abstract
    results = sections.get("results") or sections.get("experiments") or abstract
    conclusion = sections.get("conclusion") or abstract

    figure = figures[0] if figures else None
    figure_caption = (figure or {}).get("caption") or "the paper's main visual result"

    problem_sentences = pick_sentences([intro, abstract], 3, PROBLEM_RE)
    method_sentences = pick_sentences([abstract, method, intro], 3, CONTRIBUTION_RE)
    result_sentences = pick_sentences([results, abstract, conclusion], 3, RESULT_RE)
    takeaway_sentences = pick_sentences([conclusion, abstract], 2, CONTRIBUTION_RE)

    slides = []
    narrations = {
        "title": _title_narration(config, paper, abstract),
        "problem": _join_narration(
            "The paper starts from a concrete gap.",
            problem_sentences,
            "The authors argue that current methods leave an important failure mode unresolved.",
        ),
        "method": _join_narration(
            "The key idea is specific and testable.",
            method_sentences,
            "The method changes the training or inference procedure so the model can use a signal that earlier approaches ignored.",
        ),
        "figure": _figure_narration(figure_caption, method_sentences, result_sentences),
        "results": _join_narration(
            "The experiments are where the claim has to hold.",
            result_sentences,
            "Across the reported benchmarks, the proposed approach improves the main metric against the paper's baselines.",
        ),
        "takeaway": _takeaway_narration(paper, takeaway_sentences, abstract),
    }

    bullets = {
        "title": [_authors_line(paper), paper.get("primary_area") or "Accepted paper"],
        "problem": _shorten(problem_sentences, 3),
        "method": _shorten(method_sentences, 3),
        "figure": [figure_caption[:140]] if figure else ["Main visual from the paper"],
        "results": _shorten(result_sentences, 3),
        "takeaway": _shorten(takeaway_sentences, 2),
    }

    for slide_id, heading in SLIDE_PLAN:
        slides.append(
            {
                "id": slide_id,
                "heading": heading,
                "narration": narrations[slide_id],
                "bullets": bullets[slide_id] if isinstance(bullets[slide_id], list) else [bullets[slide_id]],
                "figure_id": figure["id"] if slide_id == "figure" and figure else None,
            }
        )

    extra_pool = pick_sentences([abstract, intro, method, results, conclusion], 12)
    narration = _fit_word_budget(slides, config, extra_pool)
    return {
        "title": paper["title"],
        "narration": " ".join(slide["narration"] for slide in slides),
        "slides": slides,
    }


def _llm_script(config: ConferenceConfig, paper: dict[str, Any], extracted: dict[str, Any]) -> dict[str, Any] | None:
    sections = extracted.get("sections") or {}
    figures = extracted.get("figures") or []
    figure_notes = "\n".join(f"- {fig.get('caption')}" for fig in figures[:4]) or "- No caption extracted"
    system = (
        "You write accurate conference lightning talks. Use only facts present in the paper notes. "
        "Return JSON with keys narration and slides. slides is a list of 6 objects with "
        "id, heading, narration, bullets, and figure_id. Keep the full narration between 400 and 450 words."
    )
    user = f"""
Conference: {config.name}
Title: {paper.get('title')}
Authors: {', '.join(paper.get('authors') or [])}
Primary area: {paper.get('primary_area')}
Mean review score: {paper.get('mean_score')} (individual reviews: {paper.get('review_scores')}; selection: {paper.get('selection_label') or 'n/a'})
Abstract: {paper.get('abstract')}
Introduction: {(sections.get('introduction') or '')[:1800]}
Method: {(sections.get('method') or '')[:1800]}
Results: {(sections.get('results') or sections.get('experiments') or '')[:1800]}
Conclusion: {(sections.get('conclusion') or '')[:1200]}
Figures:
{figure_notes}

Slide ids in order: title, problem, method, figure, results, takeaway.
The figure slide must discuss one real caption. Do not invent numbers.
"""
    try:
        payload = complete_json(system, user)
    except Exception as exc:
        print(f"LLM script error: {exc}", flush=True)
        return None
    if not payload or not payload.get("slides"):
        return None
    slides = payload["slides"]
    if len(slides) < 5:
        return None
    narration = payload.get("narration") or " ".join(slide.get("narration", "") for slide in slides)
    payload["narration"] = narration
    payload["slides"] = slides
    return payload


def _title_narration(config: ConferenceConfig, paper: dict[str, Any], abstract: str) -> str:
    hook = " ".join(first_sentences(abstract, 2))
    authors = _authors_line(paper)
    score_bit = _ranking_blurb(paper)
    return (
        f"Welcome to {config.short_name} {config.year}. This lightning talk covers {paper['title']}, by {authors}."
        f"{score_bit} {hook}"
    ).strip()


def _ranking_blurb(paper: dict[str, Any]) -> str:
    """One honest sentence on why this paper is in the program, from its review scores."""
    score = paper.get("score", paper.get("mean_score"))
    if not isinstance(score, (int, float)):
        return ""
    label = paper.get("score_label") or "score"
    article = "an" if label[:1].lower() in "aeiou" else "a"
    low, high = paper.get("score_min"), paper.get("score_max")
    bucket = paper.get("selection_bucket") or ""
    if bucket == "bottom":
        spread = f", with individual reviews from {low:g} to {high:g}" if low is not None and high is not None else ""
        return (
            f" It is a borderline accept, one of the lowest-scoring accepted papers, "
            f"with {article} {label} of {score:.2f}{spread}."
        )
    if bucket == "controversial":
        spread = f" from {low:g} to {high:g}" if low is not None and high is not None else ""
        return f" Reviewers disagreed on it, with scores{spread} and {article} {label} of {score:.2f}."
    return f" It is one of the highest-ranked accepted papers, with {article} {label} of {score:.2f}."


def _join_narration(lead: str, sentences: list[str], fallback: str) -> str:
    body = " ".join(sentences or [fallback])
    return f"{lead} {body}".strip()


def _figure_narration(caption: str, method_sentences: list[str], result_sentences: list[str]) -> str:
    detail = " ".join((result_sentences or method_sentences)[:1])
    caption = re.sub(r"\s+", " ", caption).strip()
    return (
        f"Look at the figure taken from the paper. {caption} "
        f"Read it as the authors' own evidence, not as a redrawn cartoon. {detail}"
    ).strip()


def _takeaway_narration(paper: dict[str, Any], sentences: list[str], abstract: str) -> str:
    body = " ".join(sentences or first_sentences(abstract, 2))
    area = paper.get("primary_area") or "this area"
    return (
        f"The takeaway for {area} is practical. {body} "
        f"If you remember one thing, remember the paper's central claim and the evidence behind it. "
        f"The full paper and reviews are linked from the conference page."
    ).strip()


def _authors_line(paper: dict[str, Any]) -> str:
    authors = [author for author in (paper.get("authors") or []) if author]
    if not authors or authors == ["Anonymous authors"]:
        return "the paper authors"
    if len(authors) == 1:
        return authors[0]
    if len(authors) == 2:
        return f"{authors[0]} and {authors[1]}"
    return f"{authors[0]}, {authors[1]}, and colleagues"


def first_sentences(text: str, count: int) -> list[str]:
    return all_usable_sentences(text)[:count]


def all_usable_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    cleaned = []
    for part in parts:
        part = _strip_heading(part.strip())
        if _usable_sentence(part):
            cleaned.append(part)
    return cleaned


def pick_sentences(texts: list[str], count: int, pattern: re.Pattern[str] | None = None) -> list[str]:
    pool: list[str] = []
    seen: set[str] = set()
    for text in texts:
        for sentence in all_usable_sentences(text):
            key = sentence.lower()
            if key in seen:
                continue
            seen.add(key)
            pool.append(sentence)
    if pattern:
        preferred = [sentence for sentence in pool if pattern.search(sentence)]
        rest = [sentence for sentence in pool if sentence not in preferred]
        pool = preferred + rest
    return pool[:count]


def _strip_heading(sentence: str) -> str:
    return re.sub(r"^\d+(?:\.\d+)*\s+[A-Z0-9][A-Z0-9 ,/\-]{8,}\s+", "", sentence).strip()


def _usable_sentence(sentence: str) -> bool:
    if len(sentence) < 40:
        return False
    if re.match(r"^(figure|fig\.|table)\s*\d+", sentence, re.I):
        return False
    if re.match(r"^\d+(?:\.\d+)*\s+[A-Z]", sentence):
        return False
    if re.match(r"^\d+,", sentence):
        return False
    letters = [char for char in sentence if char.isalpha()]
    digits = [char for char in sentence if char.isdigit()]
    if letters and len(digits) / max(len(letters), 1) > 0.22:
        return False
    uppercase = [char for char in letters if char.isupper()]
    if letters and len(uppercase) / len(letters) > 0.62:
        return False
    if sentence.count("↑") + sentence.count("↓") >= 2:
        return False
    return True


def _shorten(sentences: list[str], count: int) -> list[str]:
    bullets = []
    for sentence in sentences[:count]:
        short = sentence
        if len(short) > 110:
            short = short[:107].rsplit(" ", 1)[0] + "…"
        bullets.append(short)
    return bullets or ["See the paper for the full technical detail."]


def _bullets(text: str, count: int) -> list[str]:
    return _shorten(first_sentences(text, count), count)


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _fit_word_budget(slides: list[dict[str, Any]], config: ConferenceConfig, extra_pool: list[str]) -> str:
    # Expand short scripts with unused paper sentences, then trim long ones.
    used = " ".join(slide["narration"] for slide in slides).lower()
    unused = [sentence for sentence in extra_pool if sentence.lower() not in used]
    total = word_count(" ".join(slide["narration"] for slide in slides))
    expandable = [slide for slide in slides if slide["id"] in {"problem", "method", "results", "takeaway"}]
    cursor = 0
    while total < config.min_words and unused and expandable:
        slide = expandable[cursor % len(expandable)]
        slide["narration"] = (slide["narration"] + " " + unused.pop(0)).strip()
        cursor += 1
        total = word_count(" ".join(item["narration"] for item in slides))
    if total < config.min_words:
        takeaway = next(slide for slide in slides if slide["id"] == "takeaway")
        takeaway["narration"] = (
            takeaway["narration"]
            + " The conference page links the full paper, figures, and reviews for the complete argument."
        ).strip()
        total = word_count(" ".join(item["narration"] for item in slides))
    if total > config.max_words:
        while total > config.max_words:
            longest = max(slides, key=lambda slide: word_count(slide["narration"]))
            words = longest["narration"].split()
            if len(words) < 25:
                break
            longest["narration"] = " ".join(words[:-8])
            total = word_count(" ".join(item["narration"] for item in slides))
    return " ".join(slide["narration"] for slide in slides)
