import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Clock, ArrowRight } from "lucide-react";
import { Spinner } from "@/components/Protected";
import { publicApi } from "@/lib/api";
import { minutesLabel } from "@/lib/time";

export const Avatar = ({ user, size = "h-16 w-16 text-xl" }) => {
  const initials = (user.name || user.username || "?").split(" ").map((s) => s[0]).slice(0, 2).join("").toUpperCase();
  return user.avatar_url
    ? <img src={user.avatar_url} alt={user.name} className={`${size} rounded-full object-cover`} />
    : <div className={`${size} flex items-center justify-center rounded-full bg-zinc-200 font-cal text-zinc-700`}>{initials}</div>;
};

export const useBrandTheme = (user) => {
  const prefersDark = typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  const dark = user?.theme === "dark" || (user?.theme === "system" && prefersDark);
  const brand = dark ? user?.dark_brand_color || "#fafafa" : user?.brand_color || "#292929";
  const hex = brand.replace("#", "");
  const lum = (0.299 * parseInt(hex.slice(0, 2), 16) + 0.587 * parseInt(hex.slice(2, 4), 16) + 0.114 * parseInt(hex.slice(4, 6), 16)) / 255;
  return { dark, style: { "--brand": brand, "--brand-fg": lum > 0.6 ? "#111827" : "#ffffff" } };
};

export const PoweredBy = () => (
  <p className="mt-8 text-center text-xs text-zinc-400 dark:text-zinc-500">Powered by <span className="font-cal text-zinc-600 dark:text-zinc-300">Cal.diy</span></p>
);

export function NotFound({ text = "This page does not exist." }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-zinc-50 px-4 text-center" data-testid="not-found-page">
      <p className="font-cal text-6xl text-zinc-900">404</p>
      <p className="mt-3 text-sm text-zinc-500">{text}</p>
    </div>
  );
}

export default function PublicProfile() {
  const { username, teamSlug } = useParams();
  const url = teamSlug ? `/public/teams/${teamSlug}` : `/public/users/${username}`;
  const { data, isLoading, error } = useQuery({ queryKey: ["public-user", url], queryFn: () => publicApi("get", url), retry: false });
  const theme = useBrandTheme(data?.user);
  if (isLoading) return <Spinner />;
  if (error) return <NotFound text={teamSlug ? "This team does not exist." : "This user does not exist or hasn't set up their page yet."} />;
  const { user, event_types } = data;
  return (
    <div className={theme.dark ? "dark" : ""} style={theme.style}>
      <div className="min-h-screen bg-zinc-100 px-4 py-16 dark:bg-zinc-950" data-testid="public-profile-page">
        <div className="mx-auto max-w-3xl">
          <div className="mb-10 flex flex-col items-center text-center animate-in fade-in slide-in-from-bottom-2 duration-500">
            <Avatar user={user} size="h-20 w-20 text-2xl" />
            <h1 className="mt-4 font-cal text-3xl text-zinc-900 dark:text-white" data-testid="public-profile-name">{user.name}</h1>
            {data.members?.length > 0 && (
              <div className="mt-3 flex -space-x-2" data-testid="team-members-avatars">
                {data.members.map((m, i) => <div key={i} className="rounded-full ring-2 ring-zinc-100"><Avatar user={m} size="h-8 w-8 text-xs" /></div>)}
              </div>
            )}
            {user.bio && <p className="mt-2 max-w-md text-sm text-zinc-500 dark:text-zinc-400" data-testid="public-profile-bio">{user.bio}</p>}
          </div>
          {event_types.length === 0 ? (
            <div className="rounded-xl border border-zinc-200 bg-white p-10 text-center text-sm text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900" data-testid="public-profile-empty">
              No event types have been set up yet.
            </div>
          ) : (
            <ul className="divide-y divide-zinc-200 overflow-hidden rounded-xl border border-zinc-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900" data-testid="public-event-types-list">
              {event_types.map((et) => (
                <li key={et.id}>
                  <Link to={teamSlug ? `/team/${teamSlug}/${et.slug}` : `/${user.username}/${et.slug}`} className="group flex items-center justify-between gap-4 px-6 py-5 transition-colors hover:bg-zinc-50 dark:hover:bg-zinc-800/60" data-testid={`public-event-type-${et.slug}`}>
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-zinc-900 dark:text-white">{et.title}</p>
                      {et.description && <p className="mt-1 line-clamp-2 text-sm text-zinc-500 dark:text-zinc-400">{et.description}</p>}
                      <span className="mt-2 inline-flex items-center gap-1 rounded-md bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                        <Clock className="h-3 w-3" /> {minutesLabel(et.length)}
                      </span>
                    </div>
                    <ArrowRight className="h-4 w-4 shrink-0 text-zinc-400 transition-transform group-hover:translate-x-0.5 group-hover:text-zinc-900 dark:group-hover:text-white" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <PoweredBy />
        </div>
      </div>
    </div>
  );
}
