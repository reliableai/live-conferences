# ConfCast

**Live site: https://reliableai.github.io/live-conferences/**

ConfCast turns a conference into a virtual program. Visitors browse topical sessions and watch three-minute narrated slide talks for the papers that source selected.

The first program is **ICLR 2027**, ranked by mean OpenReview reviewer score. The same pipeline can host NeurIPS, ICML, ACL, a workshop, or a private reading group. What changes is the paper source, not the talk generator or the website.

## Architecture

```
conference YAML
    -> PaperSource plugin   (find papers, score them, download PDFs)
    -> normalized Paper records
    -> extract -> script -> render -> schedule
    -> web conference manifest
```

Every source writes the same `Paper` schema:

| Field | Meaning |
| --- | --- |
| `id`, `title`, `authors`, `abstract` | Bibliographic record |
| `primary_area`, `keywords` | Used to cluster sessions and filter the site |
| `pdf_url`, `landing_url` | PDF download and the public paper page |
| `score`, `score_label`, `score_scale_max` | Whatever ranking signal that venue uses |
| `rank`, `venue`, `decision` | Program position and acceptance label |
| `extra` | Source-specific audit data, ignored by later stages |

`extract`, `script`, `render`, `schedule`, and the web app never call OpenReview or read a CSV. They only consume `Paper` records and the files written beside each paper.

## Paper sources

| Source | Status | Ranking strategy |
| --- | --- | --- |
| `openreview` | Working | Mean official reviewer score for accepted papers |
| `manifest` | Working | Score column in a local JSON or CSV file, or manifest order |
| `anthology` | Stub | ACL Anthology proceedings, then citations or buzz |
| `citations` | Stub | Semantic Scholar / arXiv citations or social attention |

The registry lives in `src/confcast/sources/__init__.py`. Conference YAML selects a plugin with `source:`.

## Requirements

- Python 3.11+
- Node.js 20+
- `ffmpeg` and `ffprobe`
- Chrome or Chromium, unless you authenticate to OpenReview

OpenReview currently asks anonymous clients to complete a browser check. ConfCast supports:

1. `OPENREVIEW_TOKEN`
2. `OPENREVIEW_USERNAME` and `OPENREVIEW_PASSWORD`
3. Guest mode: Chrome opens, you complete **Verify you are human**, and the pipeline reuses that session

Optional upgrades:

- `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` for LLM-written scripts
- `CONFCAST_TTS_PROVIDER=openai` or `elevenlabs` for alternate voices

If no LLM key is present, ConfCast writes a deterministic extractive script from the paper abstract, sections, and figure captions.

## Setup

```bash
python3 -m pip install -e ".[dev]"
python3 -m playwright install chrome
cd web && npm install && cd ..
```

## Pilot: top 5 ICLR 2027 papers

```bash
python3 -m confcast run-all --config configs/iclr2027.yaml --limit 5
cd web && npm run dev
```

Open http://127.0.0.1:4173 and choose ICLR 2027.

The five pilot talks, captions, posters, and extracted figures are published under `web/public/conferences/iclr2027/`, so the site can be reviewed without regenerating the videos. Raw PDFs and the OpenReview page cache stay in `data/` and are not committed.

## Full ICLR 2027 batch

`configs/iclr2027.yaml` targets `ICLR.cc/2027/Conference` and selects 100 papers by default:

```bash
python3 -m confcast run-all --config configs/iclr2027.yaml --limit 100
cd web && npm run build && npm run preview
```

Stages resume from cache:

```bash
python3 -m confcast fetch --config configs/iclr2027.yaml --limit 100
python3 -m confcast extract --config configs/iclr2027.yaml
python3 -m confcast script --config configs/iclr2027.yaml
python3 -m confcast render --config configs/iclr2027.yaml
python3 -m confcast schedule --config configs/iclr2027.yaml
```

Use `--force` to rebuild a stage. Interrupted OpenReview fetches continue from the last cached page.

ICLR 2027 decisions were released on 16–17 December 2026. At build time, accepted papers could still sit on `ICLR.cc/2027/Conference/Submission`, with Accept stored on a Decision reply. The OpenReview source checks the conference venue first, then falls back to submission notes plus decisions.

Author names were still withheld on OpenReview and in the PDFs during the pilot, so talks and the site say “Anonymous authors” until the venue publishes the camera-ready names.

## Add another conference

1. Copy `configs/template.yaml` to `configs/<id>.yaml`.
2. Set `source` and `source_options`.
3. Run `python3 -m confcast run-all --config configs/<id>.yaml --limit 100`.

For another OpenReview venue, keep `source: openreview` and change the venue ids and decision labels.

For a venue that already has a curated list, use the manifest source:

```bash
python3 -m confcast fetch --config configs/examples/manifest_demo.yaml
```

## Write a new paper source

Different conferences need different ways to decide which papers belong in the virtual program. Implement that decision in one class.

1. Create `src/confcast/sources/myvenue.py`.
2. Subclass `PaperSource`.
3. Implement `discover()` and `download_pdf()`.
4. Optionally override `rank()` if the right order is not “highest score first”.
5. Register the class:

```python
from confcast.sources import register_source
from confcast.sources.myvenue import MyVenueSource

register_source(MyVenueSource)
```

Or add it to `SOURCES` in `src/confcast/sources/__init__.py`.

6. Point a YAML file at it:

```yaml
id: myconf2027
name: MyConf 2027
source: myvenue
source_options:
  proceedings_url: https://example.org/myconf/2027/papers
selection:
  limit: 100
```

`discover()` must return `Paper` objects with `score` filled in. A proceedings source might:

- scrape the ACL Anthology or a conference program page for titles, authors, abstracts, and PDF links
- resolve each paper on Semantic Scholar or arXiv
- set `score` to citation count, influential citations, or a blend with public buzz
- store the raw signals in `extra`

The anthology and citations modules are stubs that document those two strategies. They raise `NotImplementedError` until filled in. `src/confcast/sources/example.py` is an unregistered copy-paste skeleton. The manifest source is the working escape hatch for any venue: put the chosen papers, PDF URLs, and scores in JSON or CSV and let the rest of the pipeline run unchanged.

A full skeleton lives in `src/confcast/sources/example.py`. Minimal source skeleton:

```python
from pathlib import Path
from confcast.paper import Paper
from confcast.sources.base import PaperSource

class MyVenueSource(PaperSource):
    name = "myvenue"

    def discover(self, force: bool = False) -> list[Paper]:
        papers = []
        # Fetch the venue's accepted papers here.
        papers.append(Paper(
            id="paper-1",
            title="...",
            authors=["..."],
            abstract="...",
            pdf_url="https://...",
            landing_url="https://...",
            score=12.0,
            score_label="citations",
            primary_area="...",
        ))
        return papers

    def download_pdf(self, paper: Paper, dest: Path) -> None:
        ...
```

## Web app

The app is a Vite + React static site. It reads:

- `web/public/conferences/index.json`
- `web/public/conferences/<id>/conference.json`
- per-paper `talk.mp4`, `talk.vtt`, poster, and figures

Session rooms play talks back to back, with an Up Next list, 1x / 1.25x / 1.5x / 2x speed, captions, and an audio-focus mode.

The Vite build uses a relative base by default, so the same `web/dist` works at `/` or under a project path such as `https://reliableai.github.io/live-conferences/`. Hash routes keep paper and session URLs stable on static hosts. If a host needs an absolute subpath, build with:

```bash
cd web && BASE_PATH=/live-conferences/ npm run build
```

Conference JSON, posters, captions, figures, and MP4s are resolved from that base, so video and asset URLs stay under the deployed subdirectory.

## Publish this repository

- Repository: https://github.com/reliableai/live-conferences
- Live site: https://reliableai.github.io/live-conferences/

```bash
git remote add github git@github.com:reliableai/live-conferences.git
git push -u github main
```

`.github/workflows/deploy-pages.yml` builds `web/` with `BASE_PATH=/live-conferences/` and deploys `web/dist` to GitHub Pages on every push to `main` (or by hand from the Actions tab via **Run workflow**). The pilot MP4s under `web/public/conferences/` are tracked in git and are shipped with the site.

**One-time setup:** in the repository, open **Settings -> Pages** and set **Source** to **GitHub Actions**. Without this, the deploy job will fail.

## Tests

```bash
python3 -m pytest -q
cd web && npm run build
```

## License

MIT. Paper PDFs, figures, and reviews remain the property of their authors and the source venue. Generated talks are derivative summaries and should link back to the original paper page and PDF.
