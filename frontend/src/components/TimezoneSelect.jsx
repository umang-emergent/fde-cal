import { useState } from "react";
import { Check, ChevronsUpDown, Globe } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { TIMEZONES } from "@/lib/time";

export default function TimezoneSelect({ value, onChange, testId = "timezone-select", compact = false }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button type="button" data-testid={testId}
          className={`flex items-center justify-between gap-2 text-sm ${compact
            ? "rounded-md px-1 py-0.5 text-zinc-700 hover:bg-zinc-100"
            : "h-9 w-full rounded-md border border-zinc-300 bg-white px-3 hover:border-zinc-400"}`}>
          <span className="flex items-center gap-2 truncate">
            {compact && <Globe className="h-4 w-4 shrink-0 text-zinc-500" />}
            {(value || "").replace(/_/g, " ")}
          </span>
          <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 border-zinc-200 bg-white p-0 shadow-lg" align="start">
        <Command>
          <CommandInput placeholder="Search timezone..." data-testid={`${testId}-search`} />
          <CommandList className="max-h-64">
            <CommandEmpty>No timezone found.</CommandEmpty>
            <CommandGroup>
              {TIMEZONES.map((tz) => (
                <CommandItem key={tz} value={tz} keywords={[tz.replace(/_/g, " ")]} onSelect={() => { onChange(tz); setOpen(false); }}>
                  <Check className={`mr-2 h-4 w-4 ${tz === value ? "opacity-100" : "opacity-0"}`} />
                  {tz.replace(/_/g, " ")}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
