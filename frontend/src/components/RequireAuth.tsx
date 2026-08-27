// frontend/src/components/RequireAuth.tsx
import { Navigate } from "react-router-dom";
import { useSession } from "../lib/useSession";
import DotMatrixLoader from "./DotMatrixLoader";

export default function RequireAuth({ children }: { children: React.ReactNode }) {
  const { session, loading } = useSession();

  if (loading) {
    return <DotMatrixLoader />;
  }
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}
