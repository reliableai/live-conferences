import { useEffect, useMemo, useRef, useState } from "react";

const SPEEDS = [1, 1.25, 1.5, 2];

function parseHash() {
  const raw = window.location.hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  const bucket = new URLSearchParams(query).get("bucket") || "all";
  const parts = path.split("/").filter(Boolean);
  if (parts[0] !== "c" || !parts[1]) return { view: "home", bucket };
  const conferenceId = parts[1];
  if (parts[2] === "session" && parts[3]) return { view: "session", conferenceId, sessionId: parts[3], bucket };
  if (parts[2] === "paper" && parts[3]) return { view: "paper", conferenceId, paperId: parts[3], bucket };
  if (parts[2] === "papers") return { view: "papers", conferenceId, bucket };
  return { view: "program", conferenceId, bucket };
}

function routeHref(path, bucket) {
  return bucket && bucket !== "all" ? `#${path}?bucket=${encodeURIComponent(bucket)}` : `#${path}`;
}

function setBucketInHash(bucket) {
  const [path] = (window.location.hash.replace(/^#/, "") || "/").split("?");
  window.location.hash = routeHref(path, bucket).slice(1);
}

function reviewStats(paper) {
  const scores = (paper.review_scores?.length ? paper.review_scores : paper.ratings) || [];
  const mean = paper.score_mean ?? paper.score ?? paper.mean_score;
  const min = paper.score_min ?? (scores.length ? Math.min(...scores) : null);
  const max = paper.score_max ?? (scores.length ? Math.max(...scores) : null);
  return { scores, mean: mean == null ? null : Number(mean), min, max, count: scores.length };
}

function formatRange(min, max) {
  return `${Number(min).toFixed(1)}\u2013${Number(max).toFixed(1)}`;
}

function bucketOptions(manifest) {
  const papers = manifest.papers || [];
  const declared = manifest.selection?.buckets || [];
  const seen = new Map(declared.map((bucket) => [bucket.id, { id: bucket.id, label: bucket.label }]));
  for (const paper of papers) {
    if (paper.selection_bucket && !seen.has(paper.selection_bucket)) {
      seen.set(paper.selection_bucket, { id: paper.selection_bucket, label: paper.selection_label || paper.selection_bucket });
    }
  }
  const buckets = Array.from(seen.values()).map((bucket) => ({
    ...bucket,
    count: papers.filter((paper) => paper.selection_bucket === bucket.id).length,
  }));
  if (buckets.length < 2) return [];
  return [{ id: "all", label: "All", count: papers.length }, ...buckets];
}

function inBucket(paper, bucket) {
  return bucket === "all" || paper.selection_bucket === bucket;
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(seconds || 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  if (mins >= 60) {
    const hours = Math.floor(mins / 60);
    return `${hours}h ${mins % 60}m`;
  }
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

const APP_BASE = import.meta.env.BASE_URL || "./";

function withBase(path) {
  return `${APP_BASE}${String(path).replace(/^\.\//, "").replace(/^\//, "")}`;
}

function asset(conferenceId, path) {
  return withBase(`conferences/${conferenceId}/${path}`);
}

export default function App() {
  const [route, setRoute] = useState(parseHash);
  const [index, setIndex] = useState(null);
  const [manifest, setManifest] = useState(null);
  const [error, setError] = useState("");
  const bucket = route.bucket || "all";

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    fetch(withBase("conferences/index.json"))
      .then((res) => res.json())
      .then(setIndex)
      .catch(() => setError("Could not load the conference index."));
  }, []);

  useEffect(() => {
    if (!route.conferenceId) {
      setManifest(null);
      return;
    }
    setManifest(null);
    fetch(withBase(`conferences/${route.conferenceId}/conference.json`))
      .then((res) => {
        if (!res.ok) throw new Error("missing");
        return res.json();
      })
      .then(setManifest)
      .catch(() => setError("This conference program is not published yet."));
  }, [route.conferenceId]);

  const papersById = useMemo(() => {
    const map = new Map();
    for (const paper of manifest?.papers || []) map.set(paper.id, paper);
    return map;
  }, [manifest]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#/">
          <span className="brand-mark">CC</span>
          <span>
            <strong>ConfCast</strong>
            <em>Virtual conference lightning talks</em>
          </span>
        </a>
        {manifest && (
          <nav className="topnav">
            <a href={routeHref(`/c/${manifest.conference.id}`, bucket)}>Program</a>
            <a href={routeHref(`/c/${manifest.conference.id}/papers`, bucket)}>Papers</a>
          </nav>
        )}
      </header>

      <main>
        {error && <p className="banner">{error}</p>}
        {route.view === "home" && <Home index={index} />}
        {route.view !== "home" && !manifest && !error && <p className="loading">Loading program…</p>}
        {manifest && route.view === "program" && <Program manifest={manifest} papersById={papersById} bucket={bucket} />}
        {manifest && route.view === "papers" && <PaperIndex manifest={manifest} bucket={bucket} />}
        {manifest && route.view === "session" && (
          <SessionRoom manifest={manifest} sessionId={route.sessionId} papersById={papersById} bucket={bucket} />
        )}
        {manifest && route.view === "paper" && (
          <PaperDetail key={route.paperId} manifest={manifest} paper={papersById.get(route.paperId)} bucket={bucket} />
        )}
      </main>
    </div>
  );
}

function Home({ index }) {
  const conferences = index?.conferences || [];
  return (
    <section className="hero-wrap">
      <div className="hero">
        <p className="eyebrow">Accepted papers, three minutes each</p>
        <h1>Walk the program. Watch the talks. Keep the figures.</h1>
        <p className="lede">
          ConfCast turns a conference’s accepted papers, from the best-reviewed to the borderline accepts, into topical
          sessions of narrated slide talks built from the papers themselves.
        </p>
      </div>
      <div className="conference-grid">
        {conferences.length === 0 && <p className="loading">No conference program has been published yet.</p>}
        {conferences.map((conference) => (
          <a className="conference-card" key={conference.id} href={`#/c/${conference.id}`}>
            <span className="badge">{conference.short_name} {conference.year}</span>
            <h2>{conference.name}</h2>
            <p>{conference.tagline}</p>
            <small>{[conference.location, conference.dates].filter(Boolean).join(" · ")}</small>
            {conference.paper_count > 0 && (
              <small className="card-count">
                {conference.paper_count} talks
                {conference.selection ? ` · ${conference.selection}` : ""}
              </small>
            )}
          </a>
        ))}
      </div>
    </section>
  );
}

function BucketBadge({ paper, showRank = true }) {
  if (!paper.selection_bucket) return null;
  const label = paper.selection_label || paper.selection_bucket;
  return (
    <span className={`badge bucket bucket-${paper.selection_bucket}`}>
      {label}
      {showRank && paper.selection_rank ? <em>#{paper.selection_rank}</em> : null}
    </span>
  );
}

function ScoreSummary({ paper, long = false }) {
  const { scores, mean, min, max } = reviewStats(paper);
  if (mean == null || Number.isNaN(mean)) return null;
  const title = scores.length
    ? `${scores.length} review${scores.length === 1 ? "" : "s"}: ${scores.join(", ")}${paper.score_scale_max ? ` (scale max ${paper.score_scale_max})` : ""}`
    : paper.score_label || "score";
  return (
    <span className="score-summary" title={title}>
      <strong>{long ? "Mean score " : "Mean "}{mean.toFixed(2)}</strong>
      {min != null && max != null && <span className="score-range">{formatRange(min, max)}</span>}
    </span>
  );
}

function BucketFilter({ manifest, bucket }) {
  const options = bucketOptions(manifest);
  if (!options.length) return null;
  return (
    <div className="bucket-filter" role="group" aria-label="Filter by selection bucket">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          className={`${bucket === option.id ? "active" : ""} ${option.id !== "all" ? `bucket-${option.id}` : ""}`}
          aria-pressed={bucket === option.id}
          onClick={() => setBucketInHash(option.id)}
        >
          {option.id === "all" ? `All (${option.count})` : option.label}
        </button>
      ))}
    </div>
  );
}

function selectionSummary(manifest) {
  const buckets = manifest.selection?.buckets || [];
  if (buckets.length > 1) return buckets.map((item) => `${item.count} ${item.id}`).join(" + ");
  return `Top ${manifest.selection?.limit || manifest.paper_count}`;
}

function Program({ manifest, papersById, bucket }) {
  const conference = manifest.conference;
  const visibleSessions = manifest.sessions
    .map((session) => {
      const papers = session.paper_ids.map((id) => papersById.get(id)).filter((paper) => paper && inBucket(paper, bucket));
      return {
        ...session,
        papers,
        paper_count: papers.length,
        duration_sec: papers.reduce((total, paper) => total + (paper.duration_sec || 0), 0),
      };
    })
    .filter((session) => session.papers.length > 0);
  const visibleCount = visibleSessions.reduce((total, session) => total + session.paper_count, 0);
  return (
    <section>
      <div className="program-hero">
        <p className="eyebrow">{conference.location} · {conference.dates}</p>
        <h1>{conference.name}</h1>
        <p className="lede">{conference.tagline}</p>
        <div className="stat-row">
          <Stat label="Lightning talks" value={manifest.paper_count} />
          <Stat label="Topical sessions" value={manifest.sessions.length} />
          <Stat label="Selection" value={selectionSummary(manifest)} />
        </div>
      </div>
      <BucketFilter manifest={manifest} bucket={bucket} />
      {bucket !== "all" && (
        <p className="filter-note">Showing {visibleCount} talks in {visibleSessions.length} sessions.</p>
      )}
      <div className="session-grid">
        {visibleSessions.map((session) => (
          <article className="session-card" key={session.id}>
            <div className="session-card-top">
              <span className="badge">{session.track}</span>
              <span>{session.paper_count} {session.paper_count === 1 ? "paper" : "papers"} · {formatDuration(session.duration_sec)}</span>
            </div>
            <h2>{session.title}</h2>
            <ol>
              {session.papers.slice(0, 4).map((paper) => (
                <li key={paper.id}>
                  {paper.title}
                  <BucketBadge paper={paper} showRank={false} />
                </li>
              ))}
              {session.papers.length > 4 && <li className="more">+ {session.papers.length - 4} more</li>}
            </ol>
            <a className="button" href={routeHref(`/c/${conference.id}/session/${session.id}`, bucket)}>Play session</a>
          </article>
        ))}
      </div>
    </section>
  );
}

function PaperIndex({ manifest, bucket }) {
  const [query, setQuery] = useState("");
  const [area, setArea] = useState("all");
  const [minScore, setMinScore] = useState("0");
  const areas = useMemo(() => {
    return ["all", ...Array.from(new Set(manifest.papers.map((paper) => paper.primary_area).filter(Boolean))).sort()];
  }, [manifest]);
  const scaleMax = Number(manifest.papers[0]?.score_scale_max) || 10;
  const thresholds = [0.5, 0.6, 0.7, 0.8].map((share) => Math.round(scaleMax * share * 4) / 4);

  const filtered = manifest.papers.filter((paper) => {
    const haystack = `${paper.title} ${(paper.authors || []).join(" ")} ${paper.primary_area}`.toLowerCase();
    const matchesQuery = haystack.includes(query.trim().toLowerCase());
    const matchesArea = area === "all" || paper.primary_area === area;
    const matchesScore = Number(paper.score ?? paper.mean_score ?? 0) >= Number(minScore);
    return matchesQuery && matchesArea && matchesScore && inBucket(paper, bucket);
  });

  return (
    <section>
      <div className="program-hero compact">
        <p className="eyebrow">{manifest.conference.name}</p>
        <h1>Paper index</h1>
        <p className="lede">Search by title, author, or topic, and filter by selection bucket or review score.</p>
      </div>
      <BucketFilter manifest={manifest} bucket={bucket} />
      <div className="filters">
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search title, author, or topic" />
        <select value={area} onChange={(event) => setArea(event.target.value)}>
          {areas.map((item) => (
            <option key={item} value={item}>{item === "all" ? "All topics" : item}</option>
          ))}
        </select>
        <select value={minScore} onChange={(event) => setMinScore(event.target.value)}>
          <option value="0">Any mean score</option>
          {thresholds.map((value) => (
            <option key={value} value={value}>Mean score {value.toFixed(2).replace(/0$/, "")}+</option>
          ))}
        </select>
      </div>
      <p className="filter-note">{filtered.length} of {manifest.papers.length} papers</p>
      <div className="paper-list">
        {filtered.map((paper) => (
          <a className="paper-row" key={paper.id} href={routeHref(`/c/${manifest.conference.id}/paper/${paper.id}`, bucket)}>
            <img src={asset(manifest.conference.id, paper.poster)} alt="" loading="lazy" />
            <div>
              <div className="badge-row">
                {paper.selection_bucket ? <BucketBadge paper={paper} /> : <span className="badge">#{paper.rank}</span>}
                <ScoreSummary paper={paper} />
              </div>
              <h2>{paper.title}</h2>
              <p>{(paper.authors || []).slice(0, 4).join(", ") || "Authors listed in the paper"}</p>
              <small>{paper.primary_area}</small>
            </div>
          </a>
        ))}
        {filtered.length === 0 && <p className="loading">No papers match those filters.</p>}
      </div>
    </section>
  );
}

function SessionRoom({ manifest, sessionId, papersById, bucket }) {
  const session = manifest.sessions.find((item) => item.id === sessionId);
  const playlist = (session?.paper_ids || [])
    .map((id) => papersById.get(id))
    .filter((paper) => paper && inBucket(paper, bucket));
  const [index, setIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [captions, setCaptions] = useState(true);
  const [listen, setListen] = useState(false);
  const videoRef = useRef(null);
  const paper = playlist[index];

  useEffect(() => {
    setIndex(0);
  }, [sessionId, bucket]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.playbackRate = speed;
    const track = video.textTracks[0];
    if (track) track.mode = captions ? "showing" : "hidden";
  }, [speed, captions, paper, listen]);

  if (!session) return <p className="loading">Session not found.</p>;
  if (!paper) {
    return (
      <section className="room">
        <h1>{session.title}</h1>
        <BucketFilter manifest={manifest} bucket={bucket} />
        <p className="loading">No talks in this session match the selected filter.</p>
        <a className="text-link" href={routeHref(`/c/${manifest.conference.id}`, bucket)}>Back to program</a>
      </section>
    );
  }
  const sessionDuration = playlist.reduce((total, item) => total + (item.duration_sec || 0), 0);

  const playNext = () => {
    if (index < playlist.length - 1) setIndex(index + 1);
  };

  return (
    <section className={`room ${listen ? "listen-mode" : ""}`}>
      <div className="room-head">
        <div>
          <p className="eyebrow">{manifest.conference.short_name} session</p>
          <h1>{session.title}</h1>
          <p>{playlist.length} {playlist.length === 1 ? "talk" : "talks"} · {formatDuration(sessionDuration)}</p>
        </div>
        <a className="text-link" href={routeHref(`/c/${manifest.conference.id}`, bucket)}>Back to program</a>
      </div>
      <BucketFilter manifest={manifest} bucket={bucket} />

      <div className="room-layout">
        <div className="stage">
          {listen && (
            <div className="listen-card">
              <img src={asset(manifest.conference.id, paper.poster)} alt="" />
              <h2>{paper.title}</h2>
              <p>Audio focus is on. The talk keeps playing while the slide deck stays out of the way.</p>
            </div>
          )}
          <video
            key={paper.id}
            ref={videoRef}
            className={listen ? "video-hidden" : ""}
            controls
            autoPlay
            playsInline
            poster={asset(manifest.conference.id, paper.poster)}
            onEnded={playNext}
            onLoadedMetadata={(event) => {
              event.currentTarget.playbackRate = speed;
              const track = event.currentTarget.textTracks[0];
              if (track) track.mode = captions ? "showing" : "hidden";
            }}
          >
            <source src={asset(manifest.conference.id, paper.video)} type="video/mp4" />
            <track
              kind="captions"
              srcLang="en"
              label="English"
              src={asset(manifest.conference.id, paper.captions)}
              default={captions}
            />
          </video>
          <div className="player-controls">
            <div className="speed-group">
              {SPEEDS.map((value) => (
                <button key={value} className={speed === value ? "active" : ""} onClick={() => setSpeed(value)}>
                  {value}x
                </button>
              ))}
            </div>
            <button className={captions ? "active" : ""} onClick={() => setCaptions((value) => !value)}>
              Captions {captions ? "on" : "off"}
            </button>
            <button className={listen ? "active" : ""} onClick={() => setListen((value) => !value)}>
              {listen ? "Show slides" : "Listen / audio focus"}
            </button>
            <a className="text-link" href={routeHref(`/c/${manifest.conference.id}/paper/${paper.id}`, bucket)}>Paper details</a>
          </div>
          <div className="now-playing">
            <div className="badge-row">
              {paper.selection_bucket ? <BucketBadge paper={paper} /> : <span className="badge">#{paper.rank}</span>}
              <ScoreSummary paper={paper} />
            </div>
            <h2>{paper.title}</h2>
            <p>{(paper.authors || []).join(", ")}</p>
          </div>
        </div>

        <aside className="playlist">
          <h2>Up next</h2>
          {playlist.map((item, itemIndex) => (
            <button
              key={item.id}
              className={`playlist-item ${itemIndex === index ? "current" : ""}`}
              onClick={() => setIndex(itemIndex)}
            >
              <span>{itemIndex < index ? "Played" : itemIndex === index ? "Now" : "Next"}</span>
              <strong>{item.title}</strong>
              <small>
                {item.selection_label ? `${item.selection_label} · ` : ""}{formatDuration(item.duration_sec)}
              </small>
            </button>
          ))}
        </aside>
      </div>
    </section>
  );
}

function PaperDetail({ manifest, paper, bucket }) {
  const [currentTime, setCurrentTime] = useState(0);
  if (!paper) return <p className="loading">Paper not found.</p>;
  const stats = reviewStats(paper);
  const timeline = paper.timeline?.length
    ? paper.timeline
    : (paper.slides || []).map((slide, index) => ({
        start: index,
        end: index + 1,
        heading: slide.heading,
        narration: slide.narration,
      }));
  return (
    <section className="detail">
      <div className="detail-hero">
        <div>
          <p className="eyebrow">{paper.primary_area}</p>
          <div className="badge-row detail-badges">
            <BucketBadge paper={paper} />
            <ScoreSummary paper={paper} long />
          </div>
          <h1>{paper.title}</h1>
          <p className="authors">{(paper.authors || []).join(", ") || "Authors are listed in the paper PDF."}</p>
          <div className="stat-row">
            <Stat label={paper.score_label || "Score"} value={stats.mean == null ? "n/a" : stats.mean.toFixed(2)} />
            {stats.min != null && stats.max != null && (
              <Stat label={`Review range${stats.count ? ` · ${stats.count} reviews` : ""}`} value={formatRange(stats.min, stats.max)} />
            )}
            <Stat
              label={paper.selection_label ? `Rank in ${paper.selection_label}` : "Rank"}
              value={`#${paper.selection_rank || paper.rank}`}
            />
            <Stat label="Talk length" value={formatDuration(paper.duration_sec)} />
          </div>
          <div className="detail-actions">
            <a className="button" href={paper.landing_url || paper.forum_url} target="_blank" rel="noreferrer">Paper page</a>
            <a className="button ghost" href={paper.pdf_url} target="_blank" rel="noreferrer">PDF</a>
            <a className="button ghost" href={asset(manifest.conference.id, paper.video)} download>Download MP4</a>
            <a className="text-link" href={routeHref(`/c/${manifest.conference.id}/papers`, bucket)}>All papers</a>
          </div>
        </div>
        <video
          controls
          playsInline
          poster={asset(manifest.conference.id, paper.poster)}
          src={asset(manifest.conference.id, paper.video)}
          onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
        >
          <track kind="captions" srcLang="en" label="English" src={asset(manifest.conference.id, paper.captions)} default />
        </video>
      </div>
      <div className="detail-grid">
        <article>
          <h2>Abstract</h2>
          <p>{paper.abstract}</p>
        </article>
        <article>
          <h2>Transcript</h2>
          <div className="transcript">
            {timeline.map((entry, index) => {
              const active = currentTime >= (entry.start || 0) && currentTime < (entry.end || Number.POSITIVE_INFINITY);
              return (
                <p key={`${entry.heading}-${index}`} className={active ? "transcript-line active" : "transcript-line"}>
                  <strong>{entry.heading}</strong>
                  <span>{entry.narration}</span>
                </p>
              );
            })}
          </div>
        </article>
      </div>
      {paper.figures?.length > 0 && (
        <div className="figure-strip">
          {paper.figures.map((figure) => (
            <figure key={figure.id}>
              <img src={asset(manifest.conference.id, figure.src)} alt={figure.caption || "Paper figure"} />
              <figcaption>{figure.caption}</figcaption>
            </figure>
          ))}
        </div>
      )}
    </section>
  );
}

function Stat({ label, value }) {
  return (
    <div className="stat">
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}
