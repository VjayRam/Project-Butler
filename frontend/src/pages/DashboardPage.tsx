import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchMatches, updateMatchStatus, postGoogleConnection, ApiError, FunderType, MatchDto, MatchSort } from "../lib/api";
import { supabase } from "../lib/supabaseClient";
import { GOOGLE_SCOPES } from "../lib/googleScopes";
import DotMatrixLoader from "../components/DotMatrixLoader";
import SelectDropdown from "../components/SelectDropdown";

const STATUS_OPTIONS = [
  { value: "new", label: "New" },
  { value: "reviewed", label: "Reviewed" },
  { value: "applied", label: "Applied" },
  { value: "dismissed", label: "Dismissed" },
];

const SORT_LABELS: Record<MatchSort, string> = {
  fit: "Match score",
  updated: "Date updated",
  deadline: "Deadline",
};

const FUNDER_TYPE_LABELS: Record<FunderType, string> = {
  government: "Government",
  corporate: "Corporate",
  individual: "Individual",
};

const FUNDER_TYPE_FILTERS: (FunderType | null)[] = [null, "government", "corporate", "individual"];

const PAGE_SIZE = 15;
const MIN_LIST_WIDTH = 300;
const MAX_LIST_WIDTH = 560;
const DEFAULT_LIST_WIDTH = 380;

function formatDeadline(deadline: string | null): string {
  if (!deadline) return "No deadline";
  return new Date(deadline).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function formatUpdated(updatedAt: string): string {
  return new Date(updatedAt).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function sourceLabel(sourceUrl: string): string {
  try {
    return new URL(sourceUrl).hostname.replace(/^www\./, "");
  } catch {
    return sourceUrl;
  }
}

const SOURCE_TYPE_LABELS: Record<string, string> = {
  structured_feed: "Verified feed",
  ai_research: "AI-discovered",
};

function SourceTypeTag({ sourceType }: { sourceType: string }) {
  const isFeed = sourceType === "structured_feed";
  return (
    <span className={"source-type-tag" + (isFeed ? " source-type-tag--feed" : " source-type-tag--ai")}>
      {isFeed ? (
        <svg className="source-type-tag__icon" viewBox="0 0 16 16" aria-hidden="true">
          <circle cx="8" cy="8" r="5" fill="currentColor" />
        </svg>
      ) : (
        <svg className="source-type-tag__icon" viewBox="0 0 16 16" aria-hidden="true">
          <path
            fill="currentColor"
            d="M8 0c.4 2.7 1.1 4.5 2.2 5.6C11.3 6.7 13.1 7.4 16 8c-2.9.6-4.7 1.3-5.8 2.4C9.1 11.5 8.4 13.3 8 16c-.4-2.7-1.1-4.5-2.2-5.6C4.7 9.3 2.9 8.6 0 8c2.9-.6 4.7-1.3 5.8-2.4C6.9 4.5 7.6 2.7 8 0Z"
          />
        </svg>
      )}
      {SOURCE_TYPE_LABELS[sourceType] ?? sourceType}
    </span>
  );
}

function FunderTag({ funderType }: { funderType: FunderType | null }) {
  return (
    <span className={"funder-tag" + (funderType ? ` funder-tag--${funderType}` : " funder-tag--unknown")}>
      {funderType ? FUNDER_TYPE_LABELS[funderType] : "Unclassified"}
    </span>
  );
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const [matches, setMatches] = useState<MatchDto[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState<MatchSort>("deadline");
  const [funderFilter, setFunderFilter] = useState<FunderType | null>(null);
  const [page, setPage] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [listWidth, setListWidth] = useState(DEFAULT_LIST_WIDTH);
  const draggingRef = useRef(false);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      const session = data.session;
      if (session?.provider_token) {
        postGoogleConnection({
          access_token: session.provider_token,
          refresh_token: session.provider_refresh_token ?? null,
          scopes: GOOGLE_SCOPES,
        }).catch((err) => console.error("Failed to store Google connection", err));
      }
    });
  }, []);

  useEffect(() => {
    setPage(0);
  }, [sortBy, funderFilter]);

  useEffect(() => {
    setLoading(true);
    fetchMatches({
      sort: sortBy,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
      funderType: funderFilter ?? undefined,
    })
      .then(({ items, total: t }) => {
        setMatches(items);
        setTotal(t);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) {
          // No NGO profile for this account yet -- send them to finish
          // onboarding instead of showing a raw fetch error.
          navigate("/onboarding");
          return;
        }
        setError(err.message);
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sortBy, funderFilter, page]);

  useEffect(() => {
    if (matches.length === 0) {
      setSelectedId(null);
    } else if (!matches.some((m) => m.id === selectedId)) {
      setSelectedId(matches[0].id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matches]);

  const selected = matches.find((m) => m.id === selectedId) ?? null;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  function startResize(e: React.MouseEvent) {
    e.preventDefault();
    draggingRef.current = true;
    const startX = e.clientX;
    const startWidth = listWidth;

    function onMove(ev: MouseEvent) {
      if (!draggingRef.current) return;
      const next = startWidth + (ev.clientX - startX);
      setListWidth(Math.min(MAX_LIST_WIDTH, Math.max(MIN_LIST_WIDTH, next)));
    }
    function onUp() {
      draggingRef.current = false;
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
    }
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  }

  async function handleStatusChange(matchId: string, status: string) {
    await updateMatchStatus(matchId, status);
    setMatches((prev) => prev.map((m) => (m.id === matchId ? { ...m, status } : m)));
  }

  if (error) {
    return (
      <div className="page">
        <p className="alert" role="alert">{error}</p>
      </div>
    );
  }

  return (
    <div className="dashboard-page">
      <div className="dashboard-page__header">
        <p className="page__eyebrow">Phase 1 · Discovery</p>
        <h1 className="page__title">Your matches</h1>
      </div>

      {loading && matches.length === 0 && total === 0 ? (
        <div className="loading-panel">
          <DotMatrixLoader size={28} label="Loading matches" />
        </div>
      ) : total === 0 && !funderFilter ? (
        <div className="empty-state">
          No matches yet. Matches appear once the daily discovery and matching jobs have run.
        </div>
      ) : (
        <div className="dashboard-layout">
          <div className="dashboard-list" style={{ width: listWidth }}>
            <div className="dashboard-list__toolbar">
              <span className="dashboard-list__count">{total} matches</span>
              <div className="dashboard-list__sort">
                <span>Sort</span>
                <SelectDropdown
                  value={sortBy}
                  onChange={(v) => setSortBy(v as MatchSort)}
                  options={(Object.keys(SORT_LABELS) as MatchSort[]).map((key) => ({
                    value: key,
                    label: SORT_LABELS[key],
                  }))}
                />
              </div>
            </div>

            <div className="dashboard-list__filters">
              {FUNDER_TYPE_FILTERS.map((ft) => (
                <button
                  key={ft ?? "all"}
                  type="button"
                  className={"filter-chip" + (funderFilter === ft ? " filter-chip--active" : "")}
                  onClick={() => setFunderFilter(ft)}
                >
                  {ft ? FUNDER_TYPE_LABELS[ft] : "All"}
                </button>
              ))}
            </div>

            {loading ? (
              <div className="loading-panel"><DotMatrixLoader size={24} label="Loading matches" /></div>
            ) : matches.length === 0 ? (
              <div className="empty-state empty-state--inline">No matches for this filter.</div>
            ) : (
              <ul className="dashboard-list__items">
                {matches.map((m) => (
                  <li key={m.id}>
                    <button
                      type="button"
                      className={"match-row" + (m.id === selectedId ? " match-row--selected" : "")}
                      onClick={() => setSelectedId(m.id)}
                    >
                      <div className="match-row__top">
                        <FunderTag funderType={m.funder_type} />
                        <span className="match-row__score">Match score: {m.fit_score}</span>
                      </div>
                      <div className="match-row__title">{m.opportunity_title}</div>
                      <div className="match-row__meta">
                        {m.funder_name ? `${m.funder_name} · ` : ""}{formatDeadline(m.deadline)}
                        {" · "}
                        <span className={"match-row__status match-row__status--" + m.status}>{m.status}</span>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="dashboard-list__pager">
              <button type="button" className="btn btn-secondary pager-arrow" disabled={page === 0}
                aria-label="Previous page" onClick={() => setPage((p) => Math.max(0, p - 1))}>
                ‹
              </button>
              <span>Page {page + 1} of {totalPages}</span>
              <button type="button" className="btn btn-secondary pager-arrow" disabled={page + 1 >= totalPages}
                aria-label="Next page" onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}>
                ›
              </button>
            </div>
          </div>

          <div className="dashboard-resizer" onMouseDown={startResize} role="separator" aria-orientation="vertical" />

          <div className="dashboard-detail">
            {selected ? (
              <>
                <div className="dashboard-detail__top">
                  <div className="dashboard-detail__tags">
                    <FunderTag funderType={selected.funder_type} />
                    <span className="dashboard-detail__score">Match score: {selected.fit_score}</span>
                  </div>
                  <div className="dashboard-detail__status">
                    <label htmlFor="detail-status">Status</label>
                    <SelectDropdown
                      id="detail-status"
                      value={selected.status}
                      onChange={(status) => handleStatusChange(selected.id, status)}
                      options={STATUS_OPTIONS}
                    />
                  </div>
                </div>
                <h2 className="dashboard-detail__title">{selected.opportunity_title}</h2>
                <div className="dashboard-detail__meta-row">
                  {selected.funder_name && <span>{selected.funder_name}</span>}
                  <span>Deadline: {formatDeadline(selected.deadline)}</span>
                  <span>Updated {formatUpdated(selected.updated_at)}</span>
                </div>
                <p className="dashboard-detail__rationale">{selected.rationale}</p>
                <div className="dashboard-detail__source">
                  Source: <a href={selected.source_url} target="_blank" rel="noopener noreferrer">
                    {sourceLabel(selected.source_url)}
                  </a>
                  <SourceTypeTag sourceType={selected.source_type} />
                </div>
              </>
            ) : (
              <div className="dashboard-detail__empty">Select a match to see details.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
