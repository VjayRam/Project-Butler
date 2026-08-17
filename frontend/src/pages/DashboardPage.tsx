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

  if (!ngoId) return <p>Missing ngoId query param.</p>;
  if (error) return <p role="alert">{error}</p>;

  async function handleStatusChange(matchId: string, status: string) {
    await updateMatchStatus(matchId, status);
    setMatches((prev) => prev.map((m) => (m.id === matchId ? { ...m, status } : m)));
  }

  return (
    <ul>
      {matches.map((m) => (
        <li key={m.id}>
          <strong>Fit: {m.fit_score}</strong> — {m.rationale}
          <select value={m.status} onChange={(e) => handleStatusChange(m.id, e.target.value)}>
            <option value="new">New</option>
            <option value="reviewed">Reviewed</option>
            <option value="applied">Applied</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </li>
      ))}
    </ul>
  );
}
