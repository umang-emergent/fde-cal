import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Clock, ExternalLink, Copy, MoreHorizontal, Pencil, Trash2, CopyPlus, Link2, EyeOff } from "lucide-react";
import Shell from "@/components/Shell";
import { Spinner } from "@/components/Protected";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { useApi, useMe, errMsg, publicUrl } from "@/lib/api";
import { minutesLabel } from "@/lib/time";

const slugify = (s) => s.toLowerCase().trim().replace(/[^a-z0-9-]/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "");

export function EventTypeDialog({ open, onOpenChange, username, initial, onSubmit, title, cta }) {
  const [f, setF] = useState(initial);
  const [slugTouched, setSlugTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { await onSubmit({ ...f, length: Number(f.length) }); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-white sm:max-w-lg" data-testid="event-type-dialog">
        <DialogHeader>
          <DialogTitle className="font-cal text-xl">{title}</DialogTitle>
          <DialogDescription>Create a new event type for people to book times with.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <Label htmlFor="et-title">Title</Label>
            <Input id="et-title" className="mt-1.5" required placeholder="Quick chat" value={f.title} data-testid="event-type-title-input"
              onChange={(e) => setF({ ...f, title: e.target.value, slug: slugTouched ? f.slug : slugify(e.target.value) })} />
          </div>
          <div>
            <Label htmlFor="et-slug">URL</Label>
            <div className="mt-1.5 flex rounded-md border border-zinc-300">
              <span className="flex items-center whitespace-nowrap border-r border-zinc-200 bg-zinc-50 px-3 text-sm text-zinc-500">/{username}/</span>
              <input id="et-slug" className="h-9 w-full rounded-r-md px-3 text-sm outline-none" value={f.slug} data-testid="event-type-slug-input"
                onChange={(e) => { setSlugTouched(true); setF({ ...f, slug: slugify(e.target.value) }); }} />
            </div>
          </div>
          <div>
            <Label htmlFor="et-desc">Description</Label>
            <Textarea id="et-desc" className="mt-1.5" rows={3} placeholder="A quick video meeting." value={f.description} data-testid="event-type-description-input"
              onChange={(e) => setF({ ...f, description: e.target.value })} />
          </div>
          <div>
            <Label htmlFor="et-length">Duration</Label>
            <div className="mt-1.5 flex items-center rounded-md border border-zinc-300">
              <input id="et-length" type="number" min={1} max={1440} required className="h-9 w-full rounded-l-md px-3 text-sm outline-none" value={f.length} data-testid="event-type-length-input"
                onChange={(e) => setF({ ...f, length: e.target.value })} />
              <span className="px-3 text-sm text-zinc-500">minutes</span>
            </div>
          </div>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Close</Button>
            <Button type="submit" disabled={busy} data-testid="event-type-dialog-submit">{cta}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function IconBtn({ label, onClick, children, testId, href }) {
  const cls = "flex h-8 w-8 items-center justify-center text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-900";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        {href ? <a href={href} target="_blank" rel="noreferrer" className={cls} data-testid={testId}>{children}</a>
          : <button type="button" onClick={onClick} className={cls} data-testid={testId}>{children}</button>}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function EventRow({ et, username, onToggle, onDuplicate, onDelete }) {
  const nav = useNavigate();
  const path = `/${username}/${et.slug}`;
  return (
    <li className="group flex items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-zinc-50" data-testid={`event-type-row-${et.slug}`}>
      <Link to={`/event-types/${et.id}`} className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate text-sm font-semibold text-zinc-900" data-testid={`event-type-title-${et.slug}`}>{et.title}</span>
          <span className="truncate text-sm text-zinc-500">{path}</span>
          {et.hidden && <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-[11px] font-medium text-zinc-600">Hidden</span>}
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          <span className="inline-flex items-center gap-1 rounded-md bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-700">
            <Clock className="h-3 w-3" /> {minutesLabel(et.length)}
          </span>
          {et.requires_confirmation && <span className="rounded-md bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700">Requires confirmation</span>}
        </div>
      </Link>
      <div className="flex items-center gap-3">
        <Tooltip>
          <TooltipTrigger asChild>
            <span><Switch checked={!et.hidden} onCheckedChange={(c) => onToggle(et, !c)} data-testid={`event-type-hidden-toggle-${et.slug}`} /></span>
          </TooltipTrigger>
          <TooltipContent>{et.hidden ? "Show on profile" : "Hide from profile"}</TooltipContent>
        </Tooltip>
        <div className="flex overflow-hidden rounded-md border border-zinc-200 bg-white">
          <IconBtn label="Preview" href={path} testId={`event-type-preview-${et.slug}`}><ExternalLink className="h-4 w-4" /></IconBtn>
          <IconBtn label="Copy link" testId={`event-type-copy-${et.slug}`}
            onClick={() => { navigator.clipboard?.writeText(publicUrl(path)); toast.success("Link copied!"); }}>
            <Link2 className="h-4 w-4" />
          </IconBtn>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" className="flex h-8 w-8 items-center justify-center text-zinc-600 hover:bg-zinc-100" data-testid={`event-type-menu-${et.slug}`}>
                <MoreHorizontal className="h-4 w-4" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="bg-white">
              <DropdownMenuItem onClick={() => nav(`/event-types/${et.id}`)} data-testid={`event-type-edit-${et.slug}`}><Pencil className="mr-2 h-4 w-4" />Edit</DropdownMenuItem>
              <DropdownMenuItem onClick={() => onDuplicate(et)} data-testid={`event-type-duplicate-${et.slug}`}><CopyPlus className="mr-2 h-4 w-4" />Duplicate</DropdownMenuItem>
              <DropdownMenuItem onClick={() => onDelete(et)} className="text-red-600 focus:text-red-600" data-testid={`event-type-delete-${et.slug}`}><Trash2 className="mr-2 h-4 w-4" />Delete</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </li>
  );
}

export default function EventTypes() {
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const { data, isLoading } = useQuery({ queryKey: ["event-types"], queryFn: () => api("get", "/event-types") });
  const [creating, setCreating] = useState(false);
  const [dup, setDup] = useState(null);
  const [del, setDel] = useState(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["event-types"] });

  const create = async (body) => {
    try {
      const et = await api("post", "/event-types", body);
      toast.success(`Event type ${et.title} created successfully`);
      refresh();
      nav(`/event-types/${et.id}`);
    } catch (e) { toast.error(errMsg(e)); }
  };
  const duplicate = async (body) => {
    try {
      await api("post", `/event-types/${dup.id}/duplicate`, body);
      toast.success("Event type duplicated successfully");
      setDup(null);
      refresh();
    } catch (e) { toast.error(errMsg(e)); }
  };
  const toggle = async (et, hidden) => {
    try { await api("patch", `/event-types/${et.id}`, { hidden }); refresh(); toast.success("Event type updated successfully"); }
    catch (e) { toast.error(errMsg(e)); }
  };
  const remove = async () => {
    try { await api("delete", `/event-types/${del.id}`); toast.success("Event type deleted successfully"); setDel(null); refresh(); }
    catch (e) { toast.error(errMsg(e)); }
  };

  return (
    <Shell title="Event Types" subtitle="Create events to share for people to book on your calendar."
      actions={<Button onClick={() => setCreating(true)} data-testid="new-event-type-button"><Plus className="mr-1.5 h-4 w-4" />New</Button>}>
      <TooltipProvider delayDuration={200}>
        {isLoading ? <Spinner /> : data.length === 0 ? (
          <div className="flex flex-col items-center rounded-xl border border-dashed border-zinc-300 px-6 py-16 text-center" data-testid="event-types-empty">
            <div className="mb-4 rounded-full bg-zinc-100 p-4"><Link2 className="h-6 w-6 text-zinc-600" /></div>
            <h2 className="font-cal text-lg">Create your first event type</h2>
            <p className="mt-1 max-w-sm text-sm text-zinc-500">Event types enable you to share links that show available times on your calendar and allow people to make bookings with you.</p>
            <Button className="mt-6" onClick={() => setCreating(true)} data-testid="empty-new-event-type-button">New</Button>
          </div>
        ) : (
          <ul className="divide-y divide-zinc-200 overflow-hidden rounded-xl border border-zinc-200 bg-white" data-testid="event-types-list">
            {data.map((et) => (
              <EventRow key={et.id} et={et} username={me.username} onToggle={toggle} onDuplicate={setDup} onDelete={setDel} />
            ))}
          </ul>
        )}
        <div className="mt-6 flex items-center gap-2 text-xs text-zinc-400"><EyeOff className="h-3.5 w-3.5" />Hidden events are still bookable by direct link.</div>
      </TooltipProvider>
      {creating && (
        <EventTypeDialog open onOpenChange={setCreating} username={me.username} title="Add a new event type" cta="Continue"
          initial={{ title: "", slug: "", description: "", length: 15 }} onSubmit={create} />
      )}
      {dup && (
        <EventTypeDialog open onOpenChange={() => setDup(null)} username={me.username} title="Duplicate event type" cta="Continue"
          initial={{ title: `${dup.title} (copy)`, slug: `${dup.slug}-copy`, description: dup.description, length: dup.length }} onSubmit={duplicate} />
      )}
      <AlertDialog open={!!del} onOpenChange={(o) => !o && setDel(null)}>
        <AlertDialogContent className="bg-white" data-testid="delete-event-type-dialog">
          <AlertDialogHeader>
            <AlertDialogTitle>Delete event type?</AlertDialogTitle>
            <AlertDialogDescription>Anyone who you've shared this link with will no longer be able to book using it.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={remove} className="bg-red-600 hover:bg-red-700" data-testid="confirm-delete-event-type">Yes, delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Shell>
  );
}
