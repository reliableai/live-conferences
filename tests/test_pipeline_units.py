from confcast.config import load_config
from confcast.paper import Paper
from confcast.sources import get_source
from confcast.sources.manifest import ManifestSource
from confcast.sources.openreview import parse_rating
from confcast.stages.schedule import cluster_sessions
from confcast.stages.render import _caption_chunks
from confcast.stages.script import extractive_script, word_count


def test_parse_rating_handles_numeric_and_labeled_scores():
    assert parse_rating(4) == 4
    assert parse_rating("3: Good paper") == 3
    assert parse_rating("") is None


def test_paper_schema_round_trip_keeps_aliases():
    paper = Paper(id="abc", title="A paper", score=3.5, landing_url="https://example.org", score_label="citations")
    restored = Paper.from_dict(paper.to_dict())
    assert restored.score == 3.5
    assert restored.landing_url == "https://example.org"
    assert paper.to_dict()["mean_score"] == 3.5
    assert paper.to_dict()["forum_url"] == "https://example.org"


def test_registry_exposes_working_and_stub_sources():
    assert get_source("openreview").name == "openreview"
    assert get_source("manifest").name == "manifest"
    assert get_source("anthology").name == "anthology"
    assert get_source("citations").name == "citations"


def test_manifest_source_ranks_by_score(tmp_path):
    config = load_config("configs/examples/manifest_demo.yaml", limit=5)
    config.work_dir = tmp_path
    papers = ManifestSource(config).select(limit=2)
    assert [paper.id for paper in papers] == ["demo-1", "demo-2"]
    assert papers[0].score == 9.1
    assert papers[0].pdf_url.endswith("paper1.pdf")


def test_extractive_script_is_paper_grounded_and_near_target_length():
    config = load_config("configs/iclr2027.yaml", limit=5)
    paper = {
        "title": "Reliable Widgets for Long Context Models",
        "authors": ["Ada Lovelace", "Alan Turing"],
        "abstract": (
            "Long context models often lose the middle of a document. "
            "We introduce a widget that keeps intermediate evidence available during decoding. "
            "On three benchmarks the widget improves exact match by 4.2 points. "
            "The same widget also reduces citation errors when the decoder revisits an earlier passage. "
            "These gains hold for both short prompts and documents that span many thousands of tokens."
        ),
        "primary_area": "foundation models",
        "score": 3.67,
        "score_label": "OpenReview mean score",
    }
    extracted = {
        "sections": {
            "abstract": paper["abstract"],
            "introduction": paper["abstract"],
            "method": "The widget stores compressed evidence states and reloads them when the decoder asks for a citation.",
            "results": "Across three benchmarks the widget improves exact match by 4.2 points over the strongest baseline.",
            "conclusion": (
                "Keeping intermediate evidence available makes long context answers more reliable. "
                "The widget is a small change to decoding, and the reported benchmarks show why that change matters."
            ),
        },
        "figures": [{"id": "p2_1", "caption": "Figure 1: The widget reloads stored evidence during decoding."}],
    }
    script = extractive_script(config, paper, extracted)
    assert len(script["slides"]) == 6
    assert "widget" in script["narration"].lower()
    assert 300 <= word_count(script["narration"]) <= 520


def test_extractive_script_prefers_claims_over_table_text():
    config = load_config("configs/iclr2027.yaml", limit=5)
    paper = {
        "title": "Context Language Models",
        "authors": ["Anonymous authors"],
        "abstract": (
            "We introduce Context Language Models that natively manage their own context. "
            "However, current harnesses lose track of intermediate evidence during long jobs."
        ),
        "primary_area": "foundation models",
        "score": 4.0,
        "score_label": "OpenReview mean score",
    }
    extracted = {
        "sections": {
            "abstract": paper["abstract"],
            "introduction": paper["abstract"],
            "method": "Circle packing 2.541 0.03127 0.07690 OpenEvolve 2.525 0.03053 CLM 2.618 0.03653.",
            "results": "Applying the models out of the box outperforms earlier context strategies on the reported benchmarks.",
            "conclusion": "We introduce Context Language Models that natively manage their own context.",
        },
        "figures": [{"id": "p2_1", "caption": "Figure 1: Context Language Models manage their own context."}],
    }
    script = extractive_script(config, paper, extracted)
    method = next(slide for slide in script["slides"] if slide["id"] == "method")
    assert "introduce Context Language Models" in method["narration"]
    assert "2.541" not in method["narration"]


def test_caption_chunks_stay_short():
    chunks = _caption_chunks("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert chunks == [
        "one two three four five six seven eight nine ten eleven twelve",
        "thirteen",
    ]


def test_small_run_schedule_creates_multiple_sessions():
    config = load_config("configs/iclr2027.yaml", limit=5)
    papers = [
        {"id": f"p{i}", "primary_area": "Area A" if i < 3 else "Area B", "duration_sec": 180}
        for i in range(5)
    ]
    sessions = cluster_sessions(papers, config)
    assert 2 <= len(sessions) <= 3
    assert sum(session["paper_count"] for session in sessions) == 5
