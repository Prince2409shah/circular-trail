// Short names and dates, the same on every page.

export const DOCUMENTS: Record<string, string> = {
  "rbi-nbfc-kyc-2025": "NBFC KYC Directions, 2025",
  "rbi-md-kyc-2016": "KYC Master Direction, 2016",
};

export const documentName = (key: string) => DOCUMENTS[key] ?? key;

/** Notes from the server name documents by key and dates as 2024-01-31. */
export function plain(note: string): string {
  const named = Object.entries(DOCUMENTS).reduce((text, [key, name]) => text.replaceAll(key, name), note);
  const dated = named.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (iso) => day(iso));
  return dated.charAt(0).toUpperCase() + dated.slice(1);
}

export const day = (iso: string | null) =>
  iso
    ? new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      })
    : "today";

export const period = (from: string, to: string | null) =>
  to ? `${day(from)} until ${day(to)}` : `since ${day(from)}`;
