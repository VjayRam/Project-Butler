import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { fetchMatches, updateMatchStatus, MatchDto } from "../lib/api";

export default function DashboardPage() {
  const [searchParams] = useSearchParams();
  const ngoId = searchParams.get("ngoId");
  const [matches, setMatches] = useState<MatchDto[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ngoId) return;
    fetchMatches(ngoId).then(setMatches).catch((err) => setError(err.message));
  }, [ngoId]);

  if (!ngoId) {
    return (
      <div className="page">
        <div className="card">
          <p className="alert" role="alert">Missing ngoId query param.</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="page">
        <p className="alert" role="alert">{error}</p>
      </div>
    );
  }

  async function handleStatusChange(matchId: string, status: string) {
    await updateMatchStatus(matchId, status);
    setMatches((prev) => prev.map((m) => (m.id === matchId ? { ...m, status } : m)));
  }

  return (
    <div className="page">
      <p className="page__eyebrow">Phase 1 · Discovery</p>
      <h1 className="page__title">Your matches</h1>
      <p className="page__subtitle">Ranked by fit score. Update status as you review each one.</p>

      {matches.length === 0 ? (
        <div className="empty-state">
          No matches yet. Matches appear once the daily discovery and matching jobs have run.
        </div>
      ) : (
        <ul className="match-list">
          {matches.map((m, index) => (
            <li key={m.id} className="match-card" style={{ animationDelay: `${index * 60}ms` }}>
              <div className="match-card__body">
                <div className="match-card__score">Fit {m.fit_score}</div>
                <p className="match-card__rationale">{m.rationale}</p>
              </div>
              <select
                className="match-card__status"
                value={m.status}
                onChange={(e) => handleStatusChange(m.id, e.target.value)}
              >
                <option value="new">New</option>
                <option value="reviewed">Reviewed</option>
                <option value="applied">Applied</option>
                <option value="dismissed">Dismissed</option>
              </select>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
