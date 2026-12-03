import { Navigate } from "react-router-dom";
import { Show } from "@clerk/react";
import { Loader2 } from "lucide-react";
import { useMe } from "@/lib/api";

export const Spinner = () => (
  <div className="flex min-h-[50vh] items-center justify-center" data-testid="loading-spinner">
    <Loader2 className="h-6 w-6 animate-spin text-zinc-400" />
  </div>
);

function MeGate({ children, onboarding }) {
  const { data, isLoading, error } = useMe();
  if (isLoading) return <Spinner />;
  if (error) return <p className="p-8 text-sm text-red-600" data-testid="me-error">Could not load your account. Please refresh.</p>;
  if (!onboarding && !data.completed_onboarding) return <Navigate to="/onboarding" replace />;
  if (onboarding && data.completed_onboarding) return <Navigate to="/event-types" replace />;
  return children;
}

export default function Protected({ children, onboarding = false }) {
  return (
    <>
      <Show when="signed-in"><MeGate onboarding={onboarding}>{children}</MeGate></Show>
      <Show when="signed-out"><Navigate to="/sign-in" replace /></Show>
    </>
  );
}

export function RootRedirect() {
  return (
    <>
      <Show when="signed-in"><Navigate to="/event-types" replace /></Show>
      <Show when="signed-out"><Navigate to="/sign-in" replace /></Show>
    </>
  );
}
