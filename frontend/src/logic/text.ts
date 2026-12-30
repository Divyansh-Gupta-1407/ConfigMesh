import type { ChangeType } from "../api/types";

export const CHANGES: Record<ChangeType, string> = {
  environment_created: "Environment created",
  flag_created: "Flag created",
  flag_updated: "Flag changed",
  flag_archived: "Flag archived",
  rolled_back: "Rolled back",
};

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

export const formatDate = (iso: string) => dateFormat.format(new Date(iso));
