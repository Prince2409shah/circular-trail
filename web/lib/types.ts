// The same shapes as src/circulartrail/api/schemas.py. Dates are "2024-01-31".

export type Claim = {
  instrument_key: string;
  path: string;
  text: string;
  quote: string;
  valid_from: string;
  valid_to: string | null;
  doubt: string;
};

export type Change = {
  kind: string;
  path: string;
  effective_on: string | null;
  source_title: string;
  basis: string | null;
  evidence: string;
};

export type Related = { instrument_key: string; path: string; confidence: number };

export type Trail = {
  instrument_key: string;
  path: string;
  as_of: string;
  status: string;
  text: string | null;
  valid_from: string | null;
  valid_to: string | null;
  changes: Change[];
  older: Related[];
  newer: Related[];
  replaced_by: string | null;
  replaced_on: string | null;
  predecessor_unknown: boolean;
};

export type Edit = { kind: "same" | "removed" | "added"; text: string };

export type Comparison = {
  before: Trail;
  after: Trail;
  outcome: string;
  edits: Edit[];
  because: Change[];
  note: string;
};

export type Answer = {
  question: string;
  status: "answered" | "partial" | "refused" | "need_date" | "compared" | "traced";
  as_of: string | null;
  date_note: string;
  note: string;
  claims: Claim[];
  removed: number;
  trails: Trail[];
  comparisons: Comparison[];
  nearest: Hit[];
  seconds: number;
  tokens: number;
};

export type Hit = {
  instrument_key: string;
  path: string;
  text: string;
  valid_from: string;
  valid_to: string | null;
};

export type Problem = { message: string; hits: Hit[] };

export type Usage = {
  questions: number;
  refused: number;
  model_calls: number;
  cost_usd: number;
  stages: { stage: string; runs: number; p50: number; p95: number }[];
};

export type Report = { name: string; markdown: string };
