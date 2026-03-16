"use client";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const ALL_SOURCES_VALUE = "all-sources";

const SOURCE_OPTIONS = [
  "outline",
  "gitlab",
  "clawcluster",
  "n8n",
  "dify",
  "hatchet",
  "supabase",
] as const;

type EventFiltersProps = {
  sourceComponent: string | undefined;
  onSourceComponentChange: (value: string | undefined) => void;
};

export function EventFilters({
  sourceComponent,
  onSourceComponentChange,
}: EventFiltersProps) {
  return (
    <div className="w-full sm:w-60">
      <Select
        value={sourceComponent ?? ALL_SOURCES_VALUE}
        onValueChange={(value) => {
          onSourceComponentChange(
            value === ALL_SOURCES_VALUE ? undefined : value,
          );
        }}
      >
        <SelectTrigger aria-label="Filter events by source component">
          <SelectValue placeholder="All Sources" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL_SOURCES_VALUE}>All Sources</SelectItem>
          {SOURCE_OPTIONS.map((source) => (
            <SelectItem key={source} value={source}>
              {source}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
