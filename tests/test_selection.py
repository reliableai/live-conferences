import json
import shutil
import subprocess

import pytest

from confcast.config import load_config
from confcast.paper import Paper
from confcast.selection import build_specs, scale_sizes, select_buckets, summarize_buckets
from confcast.sources.openreview import OpenReviewSource
from confcast.stages.render import _slide_footer
from confcast.stages.schedule import cluster_sessions, _public_paper


def make_papers(count: int = 80) -> list[Paper]:
    papers = []
    for index in range(count):
        reviews = [float(2 + (index * 3 + offset * 2) % 7) for offset in range(3)]
        paper = Paper(id=f"p{index:03d}", title=f"Paper {index:03d}", primary_area=f"Area {index % 9}")
        paper.set_review_scores(reviews)
        paper.score = paper.score_mean
        papers.append(paper)
    return papers


def test_review_stats_are_derived_from_individual_scores():
    paper = Paper(id="a", title="A")
    paper.set_review_scores([5, 8, 5])
    assert paper.score_mean == pytest.approx(6.0)
    assert (paper.score_min, paper.score_max, paper.score_spread) == (5.0, 8.0, 3.0)
    assert paper.score_std == pytest.approx(1.4142, abs=1e-3)
    paper.set_review_scores([])
    assert paper.score_mean is None and paper.score_spread is None


def test_paper_round_trip_keeps_selection_and_stats():
    paper = Paper(id="a", title="A", score=6.0, selection_bucket="bottom", selection_label="Bottom 10 · Borderline", selection_rank=3)
    paper.set_review_scores([5, 8, 5])
    restored = Paper.from_dict(json.loads(json.dumps(paper.to_dict())))
    assert restored.selection_bucket == "bottom"
    assert restored.selection_rank == 3
    assert restored.review_scores == [5.0, 8.0, 5.0]
    assert restored.score_spread == 3.0


def test_legacy_cache_without_review_scores_uses_extra_ratings():
    restored = Paper.from_dict({"id": "a", "title": "A", "score": 3.0, "extra": {"ratings": [2, 3, 4]}})
    assert restored.review_scores == [2.0, 3.0, 4.0]
    assert restored.score_min == 2.0 and restored.score_max == 4.0


def test_scale_sizes_keeps_every_bucket_in_small_runs():
    assert scale_sizes({"top": 40, "bottom": 10, "controversial": 0}, 50) == {"top": 40, "bottom": 10, "controversial": 0}
    assert scale_sizes({"top": 40, "bottom": 10, "controversial": 0}, 5) == {"top": 4, "bottom": 1, "controversial": 0}
    assert scale_sizes({"top": 40, "bottom": 10, "controversial": 0}, 2) == {"top": 1, "bottom": 1, "controversial": 0}
    assert scale_sizes({"top": 100, "bottom": 0, "controversial": 0}, 7)["top"] == 7
    for total in range(1, 120):
        sizes = scale_sizes({"top": 40, "bottom": 10, "controversial": 5}, total)
        assert sum(sizes.values()) == total, (total, sizes)


def test_buckets_do_not_overlap_and_ranks_are_per_bucket():
    papers = make_papers()
    specs = build_specs({"top": 40, "bottom": 10})
    selected = select_buckets(papers, specs)
    assert len(selected) == 50
    assert len({p.id for p in selected}) == 50
    top = [p for p in selected if p.selection_bucket == "top"]
    bottom = [p for p in selected if p.selection_bucket == "bottom"]
    assert [p.selection_rank for p in top] == list(range(1, 41))
    assert [p.selection_rank for p in bottom] == list(range(1, 11))
    assert {p.selection_label for p in top} == {"Top 40"}
    assert {p.selection_label for p in bottom} == {"Bottom 10 · Borderline"}
    assert [p.rank for p in selected] == list(range(1, 51))
    assert min(p.score for p in top) >= max(p.score for p in bottom)
    assert [p.score for p in top] == sorted((p.score for p in top), reverse=True)
    assert [p.score for p in bottom] == sorted(p.score for p in bottom)
    others = [p for p in papers if p.selection_bucket == ""]
    assert min(p.score for p in top) >= max(p.score for p in others)
    assert max(p.score for p in bottom) <= min(p.score for p in others)


def test_overlapping_pool_is_deduplicated_not_shortened():
    papers = make_papers(12)
    selected = select_buckets(papers, build_specs({"top": 8, "bottom": 8}))
    assert len(selected) == 12
    assert sum(p.selection_bucket == "top" for p in selected) == 8
    assert sum(p.selection_bucket == "bottom" for p in selected) == 4


def test_controversial_bucket_ranks_by_spread_and_skips_single_review_papers():
    papers = []
    for index, reviews in enumerate([[5, 5, 5], [2, 8, 5], [4, 6, 5], [9], [1, 9]]):
        paper = Paper(id=f"c{index}", title=f"C{index}")
        paper.set_review_scores(reviews)
        paper.score = paper.score_mean
        papers.append(paper)
    selected = select_buckets(papers, build_specs({"controversial": 2}))
    assert [p.id for p in selected] == ["c4", "c1"]
    assert [p.selection_rank for p in selected] == [1, 2]
    assert selected[0].selection_label == "Controversial 2"


def test_min_reviews_filters_thin_papers_from_every_bucket():
    papers = make_papers(20)
    papers[0].set_review_scores([1.0])
    papers[0].score = 1.0
    selected = select_buckets(papers, build_specs({"top": 3, "bottom": 3}), min_reviews=3)
    assert "p000" not in {p.id for p in selected}


def test_bucket_summary_reports_score_ranges():
    papers = make_papers()
    specs = build_specs({"top": 40, "bottom": 10})
    selected = select_buckets(papers, specs)
    summary = {item["id"]: item for item in summarize_buckets(selected, specs)}
    assert summary["top"]["count"] == 40 and summary["bottom"]["count"] == 10
    assert summary["top"]["mean_score_min"] >= summary["bottom"]["mean_score_max"]
    assert summary["bottom"]["review_score_min"] <= summary["bottom"]["review_score_max"]
    from_dicts = summarize_buckets([p.to_dict() for p in selected], specs)
    assert from_dicts == list(summary.values())


def test_iclr2027_config_selects_top_40_and_bottom_10():
    config = load_config("configs/iclr2027.yaml")
    assert (config.top_k, config.bottom_k, config.controversial_k) == (40, 10, 0)
    assert config.limit == 50
    assert [spec.label for spec in config.selection_specs] == ["Top 40", "Bottom 10 · Borderline"]
    assert (config.video_width, config.video_height) == (1280, 720)
    trial = load_config("configs/iclr2027.yaml", limit=5)
    assert (trial.top_k, trial.bottom_k) == (4, 1)


def test_legacy_limit_config_still_means_top_k(tmp_path):
    path = tmp_path / "legacy.yaml"
    path.write_text("id: legacy\nname: Legacy\nsource: manifest\nselection:\n  limit: 7\n")
    config = load_config(path)
    assert (config.top_k, config.bottom_k, config.limit) == (7, 0, 7)
    assert [spec.label for spec in config.selection_specs] == ["Top 7"]


def _note(index: int, ratings: list[int], decision: str = "Accept") -> dict:
    return {
        "id": f"n{index:03d}",
        "forum": f"n{index:03d}",
        "number": index,
        "content": {
            "title": {"value": f"Note {index:03d}"},
            "abstract": {"value": "An abstract."},
            "primary_area": {"value": "area"},
            "venue": {"value": "ICLR 2027 Poster"},
        },
        "details": {
            "directReplies": [
                {"invitations": ["ICLR.cc/2027/Conference/Submission1/-/Decision"], "content": {"decision": {"value": decision}}},
                *[
                    {
                        "invitations": [f"ICLR.cc/2027/Conference/Submission{index}/-/Official_Review"],
                        "content": {"rating": {"value": value}, "confidence": {"value": 4}},
                    }
                    for value in ratings
                ],
            ]
        },
    }


def test_openreview_source_selects_top_and_bottom_from_accepted_only(tmp_path, monkeypatch):
    config = load_config("configs/iclr2027.yaml")
    config.work_dir = tmp_path
    notes = []
    for index in range(70):
        ratings = [2 + (index * 5 + k * 3) % 7 for k in range(3)]
        notes.append(_note(index, ratings, decision="Accept" if index % 7 else "Reject"))
    monkeypatch.setattr(OpenReviewSource, "_fetch_venue_notes", lambda self, venue_id, force: notes)
    source = OpenReviewSource(config)
    selected = source.select()
    assert len(selected) == 50
    assert not {p.id for p in selected} & {f"n{i:03d}" for i in range(0, 70, 7)}
    bottom = [p for p in selected if p.selection_bucket == "bottom"]
    assert len(bottom) == 10 and bottom[0].selection_rank == 1
    assert all(p.score_min is not None and p.score_spread is not None for p in selected)
    assert {p.score_scale_max for p in selected} == {10.0}
    assert (tmp_path / "discovered_papers.json").exists()


def test_slide_footer_and_public_paper_expose_bucket_and_scores():
    paper = Paper(id="a", title="A", score=6.0, rank=44, selection_bucket="bottom", selection_label="Bottom 10 · Borderline", selection_rank=4)
    paper.set_review_scores([5, 8, 5])
    data = paper.to_dict()
    assert _slide_footer(data) == "Bottom 10 · Borderline  ·  score 6.00  ·  reviews 5–8"
    config = load_config("configs/iclr2027.yaml")
    public = _public_paper(config, data)
    assert public["selection_bucket"] == "bottom"
    assert public["score_min"] == 5.0 and public["score_max"] == 8.0
    assert public["review_scores"] == [5.0, 8.0, 5.0]
    assert public["poster"].endswith("poster.png") and public["captions"].endswith("captions.vtt")


def test_fifty_papers_cluster_into_clean_topical_sessions():
    config = load_config("configs/iclr2027.yaml")
    areas = ["LLMs"] * 14 + ["Vision"] * 9 + ["RL"] * 7 + ["Safety"] * 5 + ["Theory"] * 4
    areas += ["Audio", "Graphs", "Neuro", "Robotics", "Optimization", "Climate", "Privacy", "Probabilistic", "Data", "Other"]
    areas += ["Audio", "Graphs", "Neuro", "Robotics", "Optimization"]
    papers = [
        {"id": f"p{i}", "rank": i + 1, "primary_area": area, "duration_sec": 180}
        for i, area in enumerate(areas[:50])
    ]
    sessions = cluster_sessions(papers, config)
    ids = [pid for session in sessions for pid in session["paper_ids"]]
    assert sorted(ids) == sorted(p["id"] for p in papers)
    assert len(ids) == len(set(ids)) == 50
    assert all(3 <= session["paper_count"] <= 8 for session in sessions)
    assert 6 <= len(sessions) <= 12
    for session in sessions:
        assert session["paper_ids"] == sorted(session["paper_ids"], key=lambda pid: int(pid[1:]))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_720p_segment_encoding_is_small_and_720p(tmp_path):
    from PIL import Image
    from confcast.stages.render import _segment

    config = load_config("configs/iclr2027.yaml")
    slide = tmp_path / "slide.png"
    Image.effect_noise((1280, 720), 12).convert("RGB").save(slide)
    audio = tmp_path / "tone.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "anoisesrc=d=20:c=pink:r=24000", "-ac", "1", str(audio)],
        check=True,
        capture_output=True,
    )
    out = tmp_path / "seg.mp4"
    _segment(slide, audio, out, config)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name", "-of", "json", str(out)],
        check=True,
        capture_output=True,
        text=True,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert (stream["width"], stream["height"], stream["codec_name"]) == (1280, 720, "h264")
    assert out.stat().st_size > 0
