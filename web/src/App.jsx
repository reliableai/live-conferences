import { useEffect, useMemo, useRef, useState } from "react";

const SPEEDS = [1, 1.25, 1.5, 2];

function parseHash() {
  const raw = window.location.hash.replace(/^#/, "") || "/";
  const parts = raw.split("/").filter(Boolean);
  if (parts[0] !== "c" || !parts[1]) return { view: "home" };
  const conferenceId = parts[1];
  if (parts[2] === "session" && parts[3]) return { view: "session", conferenceId, sessionId: parts[3] };
  if (parts[2] === "paper" && parts[3]) return { view: "paper", conferenceId, paperId: parts[3] };
  if (parts[2] === "papers") return { view: "papers", conferenceId };
  return { view: "program", conferenceId };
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
            <a href={`#/c/${manifest.conference.id}`}>Program</a>
            <a href={`#/c/${manifest.conference.id}/papers`}>Papers</a>
          </nav>
        )}
      </header>

      <main>
        {error && <p className="banner">{error}</p>}
        {route.view === "home" && <Home index={index} />}
        {route.view !== "home" && !manifest && !error && <p className="loading">Loading program…</p>}
        {manifest && route.view === "program" && <Program manifest={manifest} papersById={papersById} />}
        {manifest && route.view === "papers" && <PaperIndex manifest={manifest} />}
        {manifest && route.view === "session" && (
          <SessionRoom manifest={manifest} sessionId={route.sessionId} papersById={papersById} />
        )}
        {manifest && route.view === "paper" && (
          <PaperDetail key={route.paperId} manifest={manifest} paper={papersById.get(route.paperId)} />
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
          ConfCast turns a conference’s top accepted papers into topical sessions of narrated slide talks,
          built from the papers themselves.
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
          </a>
        ))}
      </div>
    </section>
  );
}

function Program({ manifest, papersById }) {
  const conference = manifest.conference;
  return (
    <section>
      <div className="program-hero">
        <p className="eyebrow">{conference.location} · {conference.dates}</p>
        <h1>{conference.name}</h1>
        <p className="lede">{conference.tagline}</p>
        <div className="stat-row">
          <Stat label="Lightning talks" value={manifest.paper_count} />
          <Stat label="Topical sessions" value={manifest.sessions.length} />
          <Stat label="Selection" value={`Top ${manifest.selection?.limit || manifest.paper_count}`} />
        </div>
      </div>
      <div className="session-grid">
        {manifest.sessions.map((session) => (
          <article className="session-card" key={session.id}>
            <div className="session-card-top">
              <span className="badge">{session.track}</span>
              <span>{session.paper_count} {session.paper_count === 1 ? "paper" : "papers"} · {formatDuration(session.duration_sec)}</span>
            </div>
            <h2>{session.title}</h2>
            <ol>
              {session.paper_ids.slice(0, 4).map((paperId) => (
                <li key={paperId}>{papersById.get(paperId)?.title}</li>
              ))}
            </ol>
            <a className="button" href={`#/c/${conference.id}/session/${session.id}`}>Play session</a>
          </article>
        ))}
      </div>
    </section>
  );
}

function PaperIndex({ manifest }) {
  const [query, setQuery] = useState("");
  const [area, setArea] = useState("all");
  const [minScore, setMinScore] = useState("0");
  const areas = useMemo(() => {
    return ["all", ...Array.from(new Set(manifest.papers.map((paper) => paper.primary_area).filter(Boolean))).sort()];
  }, [manifest]);

  const filtered = manifest.papers.filter((paper) => {
    const haystack = `${paper.title} ${(paper.authors || []).join(" ")} ${paper.primary_area}`.toLowerCase();
    const matchesQuery = haystack.includes(query.trim().toLowerCase());
    const matchesArea = area === "all" || paper.primary_area === area;
    const matchesScore = Number(paper.score ?? paper.mean_score ?? 0) >= Number(minScore);
    return matchesQuery && matchesArea && matchesScore;
  });

  return (
    <section>
      <div className="program-hero compact">
        <p className="eyebrow">{manifest.conference.name}</p>
        <h1>Paper index</h1>
        <p className="lede">Search by title, author, or topic, and filter by ranking score.</p>
      </div>
      <div className="filters">
        <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search title, author, or topic" />
        <select value={area} onChange={(event) => setArea(event.target.value)}>
          {areas.map((item) => (
            <option key={item} value={item}>{item === "all" ? "All topics" : item}</option>
          ))}
        </select>
        <select value={minScore} onChange={(event) => setMinScore(event.target.value)}>
          <option value="0">Any score</option>
          <option value="3">Score 3.0+</option>
          <option value="3.5">Score 3.5+</option>
          <option value="3.75">Score 3.75+</option>
        </select>
      </div>
      <div className="paper-list">
        {filtered.map((paper) => (
          <a className="paper-row" key={paper.id} href={`#/c/${manifest.conference.id}/paper/${paper.id}`}>
            <img src={asset(manifest.conference.id, paper.poster)} alt="" />
            <div>
              <span className="badge">#{paper.rank} · {Number(paper.score ?? paper.mean_score).toFixed(2)}</span>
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

function SessionRoom({ manifest, sessionId, papersById }) {
  const session = manifest.sessions.find((item) => item.id === sessionId);
  const playlist = (session?.paper_ids || []).map((id) => papersById.get(id)).filter(Boolean);
  const [index, setIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [captions, setCaptions] = useState(true);
  const [listen, setListen] = useState(false);
  const videoRef = useRef(null);
  const paper = playlist[index];

  useEffect(() => {
    setIndex(0);
  }, [sessionId]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.playbackRate = speed;
    const track = video.textTracks[0];
    if (track) track.mode = captions ? "showing" : "hidden";
  }, [speed, captions, paper, listen]);

  if (!session || !paper) return <p className="loading">Session not found.</p>;

  const playNext = () => {
    if (index < playlist.length - 1) setIndex(index + 1);
  };

  return (
    <section className={`room ${listen ? "listen-mode" : ""}`}>
      <div className="room-head">
        <div>
          <p className="eyebrow">{manifest.conference.short_name} session</p>
          <h1>{session.title}</h1>
          <p>{session.paper_count} {session.paper_count === 1 ? "talk" : "talks"} · {formatDuration(session.duration_sec)}</p>
        </div>
        <a className="text-link" href={`#/c/${manifest.conference.id}`}>Back to program</a>
      </div>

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
            <a className="text-link" href={`#/c/${manifest.conference.id}/paper/${paper.id}`}>Paper details</a>
          </div>
          <div className="now-playing">
            <span className="badge">#{paper.rank} · {paper.score_label || "score"} {Number(paper.score ?? paper.mean_score).toFixed(2)}</span>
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
              <small>{formatDuration(item.duration_sec)}</small>
            </button>
          ))}
        </aside>
      </div>
    </section>
  );
}

function PaperDetail({ manifest, paper }) {
  const [currentTime, setCurrentTime] = useState(0);
  if (!paper) return <p className="loading">Paper not found.</p>;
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
          <h1>{paper.title}</h1>
          <p className="authors">{(paper.authors || []).join(", ") || "Authors are listed in the paper PDF."}</p>
          <div className="stat-row">
            <Stat label={paper.score_label || "Score"} value={Number(paper.score ?? paper.mean_score).toFixed(2)} />
            <Stat label="Rank" value={`#${paper.rank}`} />
            <Stat label="Talk length" value={formatDuration(paper.duration_sec)} />
          </div>
          <div className="detail-actions">
            <a className="button" href={paper.landing_url || paper.forum_url} target="_blank" rel="noreferrer">Paper page</a>
            <a className="button ghost" href={paper.pdf_url} target="_blank" rel="noreferrer">PDF</a>
            <a className="button ghost" href={asset(manifest.conference.id, paper.video)} download>Download MP4</a>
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
