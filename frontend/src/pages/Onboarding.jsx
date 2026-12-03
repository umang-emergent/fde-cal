import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowRight, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import TimezoneSelect from "@/components/TimezoneSelect";
import WeeklyEditor from "@/components/WeeklyEditor";
import { useApi, useMe, errMsg } from "@/lib/api";
import { browserTz, dayjs } from "@/lib/time";

const STEPS = [
  { title: "Welcome to Cal.diy!", sub: "We just need some basic info to get your profile setup. You'll be able to edit this later." },
  { title: "Set your availability", sub: "Define ranges of time when you are available. You can customise all of this later in the availability page." },
  { title: "Nearly there!", sub: "Last thing, a brief description about you. This will be shown on your personal booking page." },
];

const defaultAv = () => [0, 1, 2, 3, 4, 5, 6].map((d) => (d === 0 || d === 6 ? [] : [{ start: "09:00", end: "17:00" }]));

export default function Onboarding() {
  const { data: me } = useMe();
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [form, setForm] = useState({
    name: me.name || "",
    username: me.username || (me.email || "").split("@")[0].toLowerCase().replace(/[^a-z0-9_.-]/g, ""),
    timezone: browserTz(),
    bio: "",
    availability: defaultAv(),
  });
  const [avail, setAvail] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!form.username) return setAvail(null);
    const t = setTimeout(async () => {
      try { setAvail(await api("get", `/username-available?username=${encodeURIComponent(form.username)}`)); } catch { setAvail(null); }
    }, 350);
    return () => clearTimeout(t);
  }, [form.username, api]);

  const finish = async () => {
    setSaving(true);
    try {
      const u = await api("post", "/me/onboarding", form);
      qc.setQueryData(["me"], u);
      toast.success("You're all set!");
      nav("/event-types", { replace: true });
    } catch (e) {
      toast.error(errMsg(e));
      setSaving(false);
    }
  };

  const canNext = step !== 0 || (form.name.trim() && form.username && avail?.available);

  return (
    <div className="min-h-screen bg-zinc-50 px-4 py-12" data-testid="onboarding-page">
      <div className="mx-auto max-w-2xl">
        <div className="mb-6">
          <h1 className="font-cal text-3xl tracking-tight text-zinc-900" data-testid="onboarding-title">{STEPS[step].title}</h1>
          <p className="mt-2 text-sm text-zinc-500">{STEPS[step].sub}</p>
          <p className="mt-5 text-xs font-medium text-zinc-500">Step {step + 1} of 3</p>
          <div className="mt-2 flex gap-1.5">
            {STEPS.map((_, i) => <div key={i} className={`h-1.5 flex-1 rounded-full ${i <= step ? "bg-zinc-900" : "bg-zinc-200"}`} />)}
          </div>
        </div>
        <div className="rounded-xl border border-zinc-200 bg-white p-6 shadow-sm md:p-8">
          {step === 0 && (
            <div className="space-y-5">
              <div>
                <Label htmlFor="username">Username</Label>
                <div className="mt-1.5 flex rounded-md border border-zinc-300 focus-within:ring-2 focus-within:ring-zinc-900/10">
                  <span className="flex max-w-[45%] items-center truncate whitespace-nowrap border-r border-zinc-200 bg-zinc-50 px-3 text-sm text-zinc-500">{window.location.host}/</span>
                  <input id="username" className="h-9 flex-1 rounded-r-md px-3 text-sm outline-none" value={form.username} data-testid="onboarding-username-input"
                    onChange={(e) => setForm({ ...form, username: e.target.value.toLowerCase() })} />
                </div>
                {avail && (
                  <p className={`mt-1.5 text-xs ${avail.available ? "text-emerald-600" : "text-red-600"}`} data-testid="username-availability">
                    {avail.available ? "Username is available" : avail.message}
                  </p>
                )}
              </div>
              <div>
                <Label htmlFor="name">Full name</Label>
                <Input id="name" className="mt-1.5" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} data-testid="onboarding-name-input" />
              </div>
              <div>
                <Label>Timezone</Label>
                <div className="mt-1.5"><TimezoneSelect value={form.timezone} onChange={(tz) => setForm({ ...form, timezone: tz })} testId="onboarding-timezone-select" /></div>
                <p className="mt-1.5 text-xs text-zinc-500">Current time {dayjs().tz(form.timezone).format("h:mma")}</p>
              </div>
            </div>
          )}
          {step === 1 && <WeeklyEditor value={form.availability} onChange={(av) => setForm({ ...form, availability: av })} />}
          {step === 2 && (
            <div>
              <Label htmlFor="bio">About</Label>
              <Textarea id="bio" rows={5} className="mt-1.5" placeholder="A little something about yourself." value={form.bio}
                onChange={(e) => setForm({ ...form, bio: e.target.value })} data-testid="onboarding-bio-input" />
            </div>
          )}
          <div className="mt-8 flex justify-between">
            {step > 0 ? <Button variant="ghost" onClick={() => setStep(step - 1)} data-testid="onboarding-back-button">Back</Button> : <span />}
            {step < 2 ? (
              <Button onClick={() => setStep(step + 1)} disabled={!canNext} data-testid="onboarding-next-button">
                Next step <ArrowRight className="ml-1.5 h-4 w-4" />
              </Button>
            ) : (
              <Button onClick={finish} disabled={saving} data-testid="onboarding-finish-button">
                Finish <Check className="ml-1.5 h-4 w-4" />
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
