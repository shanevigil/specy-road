/**
 * PM decisions from the status modal (M17.15): answer an open ledger question, or approve a claimed leaf over
 * reviewer blocks, through `POST /api/pm-decisions`.
 *
 * Pure helpers only, so vitest drives the whole confirm flow without a DOM: what the report offers, the form's
 * errors, the decision preview and the request it fixes, the send (the fetch injected) and the result
 * text. Nothing is sent before recording: `reviewDecision` returns the request, and **Record decision** sends
 * exactly that one. The code goes only into the `X-PM-Decision-Code` header, never into the body or a URL.
 */
import type { GrindLedgerEntry, GrindStatusReport } from "./grindStatus";

export const DECISION_CODE_HEADER = "X-PM-Decision-Code";
export const PM_DECISIONS_URL = "/api/pm-decisions";
const ANSWERABLE = ["decision", "human-action"];

/** What an approval over a block offers for one claimed leaf, as the status sends it. */
export type ApprovalOffer = { id: string; title: string; commit: string; settles: string[]; request_digest: string };

/** What the PM decides about. */
export type DecisionTarget =
  | { kind: "answer"; entry: GrindLedgerEntry }
  | { kind: "approve-over-block"; leaf: ApprovalOffer };

/** An option label, or Other: the words alone. */
export type AnswerChoice = { label: string } | { other: true };

export type DecisionForm = {
  target: DecisionTarget | null;
  /** Answers only. */
  choice: AnswerChoice | null;
  words: string;
  /** The code `specy-road gui` printed; page memory only (`decisionCodeStore`). */
  code: string;
};

export const EMPTY_FORM: DecisionForm = { target: null, choice: null, words: "", code: "" };

/**
 * The decision code for this page load: a module variable, so it outlives the Status modal, which is unmounted
 * whenever it closes, and is gone on reload. Never in web storage, a URL or a request body. Components read it
 * through `useSyncExternalStore(decisionCodeStore.subscribe, decisionCodeStore.get)`.
 */
let pageDecisionCode = "";
const codeListeners = new Set<() => void>();
export const decisionCodeStore = {
  get: (): string => pageDecisionCode,
  set: (code: string): void => {
    pageDecisionCode = code;
    for (const listener of codeListeners) listener();
  },
  subscribe: (listener: () => void): (() => void) => {
    codeListeners.add(listener);
    return () => {
      codeListeners.delete(listener);
    };
  },
};

/** The open decision and human-action entries the status lists in scope. */
export function answerableEntries(report: GrindStatusReport): GrindLedgerEntry[] {
  return report.decisions.ledger.filter((e) => ANSWERABLE.includes(e.kind) && Boolean(e.request_digest));
}

/**
 * The claimed leaves the server says can be approved over their blocks. A server from before M17.15 sends no
 * `can_approve_over_block`, so it offers none.
 */
export function approvalOffers(report: GrindStatusReport): ApprovalOffer[] {
  const out: ApprovalOffer[] = [];
  for (const leaf of [...report.held, ...report.active]) {
    const group = report.groups?.find((g) => g.member_digests?.[leaf.id]);
    const digest = group?.member_digests?.[leaf.id];
    if (leaf.can_approve_over_block === true && typeof leaf.commit === "string" && Array.isArray(leaf.settles)
        && digest) {
      out.push({ id: leaf.id, title: leaf.title, commit: leaf.commit, settles: leaf.settles,
        request_digest: digest });
    }
  }
  return out;
}

/** Every target the report offers, answers first. */
export function decisionTargets(report: GrindStatusReport): DecisionTarget[] {
  return [
    ...answerableEntries(report).map((entry): DecisionTarget => ({ kind: "answer", entry })),
    ...approvalOffers(report).map((leaf): DecisionTarget => ({ kind: "approve-over-block", leaf })),
  ];
}

export function targetLabel(t: DecisionTarget): string {
  return t.kind === "answer"
    ? `Answer ${t.entry.id} (${t.entry.kind}, node ${t.entry.node}): ${t.entry.summary ?? ""}`
    : `Approve ${t.leaf.id} ${t.leaf.title} over the block`;
}

/** Why the form cannot be previewed yet, or null. */
export function formError(form: DecisionForm): string | null {
  if (!form.target) return "Choose what to decide.";
  if (form.target.kind === "answer" && !form.choice) return "Choose one of the options, or Other.";
  if (!form.words.trim()) return "Say why, in your own words.";
  // One line: the server refuses a line break, and an answer's planning-sheet record is one line.
  if (/[\r\n]/.test(form.words.trim())) return "Keep your words on one line.";
  if (!form.code.trim()) return "Enter the code `specy-road gui` printed in its terminal.";
  return null;
}

export type DecisionRequest = {
  body: Record<string, unknown>;
  headers: Record<string, string>;
};

export type ReviewedDecision =
  | { ok: true; lines: string[]; request: DecisionRequest }
  | { ok: false; error: string };

/**
 * The **Preview decision** step: every part the PM chose or settles, and the one request **Record decision**
 * sends. For an answer: the entry, the option (or Other) and the words; for an approval: the leaf, the commit,
 * every line it settles and the words. The request carries the commit and settles exactly as shown.
 */
export function reviewDecision(form: DecisionForm): ReviewedDecision {
  const error = formError(form);
  if (error || !form.target) return { ok: false, error: error ?? "" };
  const words = form.words.trim();
  const headers = { "Content-Type": "application/json", [DECISION_CODE_HEADER]: form.code.trim() };
  const t = form.target;
  if (t.kind === "answer") {
    const label = form.choice && "label" in form.choice ? form.choice.label : null;
    return {
      ok: true,
      lines: [
        `Answer ${t.entry.id} (${t.entry.kind}, node ${t.entry.node}): ${t.entry.summary ?? ""}`,
        label === null ? "Option: Other (the words alone)" : `Option: ${label}`,
        `Words: ${words}`,
        `Answer to record: ${label === null ? words : `${label}: ${words}`}`,
      ],
      request: { body: { kind: "answer", id: t.entry.id, option: label, words, expect: t.entry.request_digest }, headers },
    };
  }
  return {
    ok: true,
    lines: [
      `Approve ${t.leaf.id} ${t.leaf.title} over the block`,
      `Commit: ${t.leaf.commit}`,
      "Settles:",
      ...t.leaf.settles.map((s) => `  ${s}`),
      `Words: ${words}`,
    ],
    request: {
      body: { kind: "approve-over-block", node_id: t.leaf.id, commit: t.leaf.commit, settles: t.leaf.settles, words, expect: t.leaf.request_digest },
      headers,
    },
  };
}

export type DecisionRecorded = {
  id: string;
  integration_commit: string | null;
  destination: string;
  gate_met?: boolean;
  criterion?: string;
  detail?: string;
};

export type DecisionResult =
  | { kind: "ok"; recorded: DecisionRecorded }
  | { kind: "refused"; status: number; detail: string }
  | { kind: "pending"; status: number; detail: string }
  | { kind: "error"; message: string };

/** **Record decision**: one POST of the previewed request; never throws. */
export async function sendDecision(fetchImpl: typeof fetch, request: DecisionRequest): Promise<DecisionResult> {
  try {
    const r = await fetchImpl(PM_DECISIONS_URL, {
      method: "POST",
      headers: request.headers,
      body: JSON.stringify(request.body),
    });
    if (r.status === 404) return { kind: "refused", status: 404, detail: "the server does not take PM decisions" };
    const body = (await r.json()) as { detail?: unknown; status?: string };
    if (!r.ok) return { kind: body.status === "pending" ? "pending" : "refused", status: r.status, detail: String(body.detail) };
    return { kind: "ok", recorded: body as DecisionRecorded };
  } catch (e: unknown) {
    return { kind: "error", message: String(e) };
  }
}

/** The result as the modal shows it. */
export function resultText(result: DecisionResult): string {
  if (result.kind === "error") return result.message;
  if (result.kind === "pending") return `Pending: ${result.detail}`;
  if (result.kind === "refused") return `Not recorded (${result.status}): ${result.detail}`;
  const r = result.recorded;
  const where = r.integration_commit ? `${r.destination} as ${r.integration_commit}` : r.destination;
  const head = `Recorded ${r.id} on ${where}.`;
  if (!r.integration_commit) return `${head} This private answer has no gate effect.`;
  if (r.criterion) return `${head} Criterion ${r.criterion} answered.`;
  if (r.gate_met === true) return `${head} The review gate is met.`;
  if (r.gate_met === false) return `${head} ${r.detail ?? "The review gate is still not met."}`;
  return `${head} A coordinator processes it at its next status check.`;
}
