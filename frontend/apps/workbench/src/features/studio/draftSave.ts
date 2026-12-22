/** Outcome of auto-saving a draft before it is frozen or exported. */
export type DraftSaveResult =
  | "saved"
  /** Nothing was stored; the reason is already shown next to the editor. */
  | "failed"
  /** Stored, but the server rebuilt the statistics, so the user should look before continuing. */
  | "needs-review";
