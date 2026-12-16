/// <reference types="node" />
import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import modalSource from "./components/StatusModal.tsx?raw";
import { StatusModal } from "./components/StatusModal";
import { publishedCommitText } from "./components/PublishRoadmapModal";
import { BROWSER_PREF_KEYS } from "./repoBrowserPrefs";
import mockJson from "./fixtures/grind_status_mock.json";
import {
  GRIND_SCOPE_PROMPT,
  applyGrindStatus,
  grindStatusSections,
  grindStatusUrl,
  lastUpdatedText,
  loadFailureText,
  loadGrindStatus,
  loadGrindStatusForWindow,
  pollGrindStatus,
  requestScope,
  type GrindScope,
  type GrindStatusLoad,
  type GrindStatusReport,
  type GrindStatusState,
} from "./grindStatus";

const mock = mockJson as unknown as GrindStatusReport;
/** The one stylesheet `main.tsx` loads; read from disk because vitest turns CSS imports into "". */
const shippedCss = readFileSync(new URL("./index.css", import.meta.url), "utf8");
const json = (body: unknown, status: number) => new Response(JSON.stringify(body), { status });

function recordingFetch(reply: (url: string) => Promise<Response>) {
  const requests: string[] = [];
  const fetchImpl = ((input: RequestInfo | URL) => {
    requests.push(String(input));
    return reply(String(input));
  }) as typeof fetch;
  return { requests, fetchImpl };
}

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

const A: GrindScope = { until: "M1", under: "" };
const B: GrindScope = { until: "", under: "M2" };

describe("loadGrindStatus", () => {
  it("200 is the report, the scope in the query", async () => {
    const { requests, fetchImpl } = recordingFetch(() => Promise.resolve(json(mock, 200)));
    expect(await loadGrindStatus(fetchImpl, { until: " M1 ", under: "M2" })).toEqual({ kind: "ok", report: mock });
    expect(await loadGrindStatus(fetchImpl, { until: "", under: "" })).toEqual({ kind: "ok", report: mock });
    expect(requests).toEqual(["/api/grind-status?until=M1&under=M2", "/api/grind-status"]);
  });

  it("404 is unavailable with its text; 400 is refused with the detail unchanged", async () => {
    const r404 = await loadGrindStatus(
      recordingFetch(() => Promise.resolve(json({ detail: "no API route" }, 404))).fetchImpl,
      A,
    );
    expect(r404).toEqual({ kind: "unavailable" });
    expect(loadFailureText(r404 as Exclude<GrindStatusLoad, { kind: "ok" }>)).toBe(
      "the server does not provide the status",
    );
    const detail = "grind-session --status needs a scope: pass --until NODE or --under NODE, or start a session";
    const r400 = await loadGrindStatus(recordingFetch(() => Promise.resolve(json({ detail }, 400))).fetchImpl, A);
    expect(r400).toEqual({ kind: "refused", detail });
    expect(loadFailureText(r400 as Exclude<GrindStatusLoad, { kind: "ok" }>)).toBe(detail);
  });

  it("never throws: a network failure is an error", async () => {
    const r = await loadGrindStatus(recordingFetch(() => Promise.reject(new TypeError("offline"))).fetchImpl, A);
    expect(r).toEqual({ kind: "error", message: "TypeError: offline" });
  });

  it("a blank scope sends no request; a bare call's 400 still comes back from loadGrindStatus", async () => {
    const { requests, fetchImpl } = recordingFetch(() => Promise.resolve(json(mock, 200)));
    expect(await loadGrindStatusForWindow(fetchImpl, { until: "", under: "" })).toBeNull();
    expect(await loadGrindStatusForWindow(fetchImpl, { until: "  ", under: "\t" })).toBeNull();
    expect(requests).toEqual([]);
    expect(await loadGrindStatusForWindow(fetchImpl, A)).toEqual({ kind: "ok", report: mock });
    expect(requests).toEqual(["/api/grind-status?until=M1"]);
    const detail = "grind-session --status needs a scope: pass --until NODE or --under NODE, or start a session";
    const bare = await loadGrindStatus(
      recordingFetch(() => Promise.resolve(json({ detail }, 400))).fetchImpl,
      { until: "", under: "" },
    );
    expect(bare).toEqual({ kind: "refused", detail });
    expect(loadFailureText(bare as Exclude<GrindStatusLoad, { kind: "ok" }>)).toBe(detail);
  });
});

describe("pollGrindStatus", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("loads at open and every 60 s; none after stop", async () => {
    let loads = 0;
    const poll = pollGrindStatus(async () => void (loads += 1), 60);
    expect(loads).toBe(1);
    await vi.advanceTimersByTimeAsync(59_999);
    expect(loads).toBe(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(loads).toBe(2);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(loads).toBe(3);
    poll.stop();
    await vi.advanceTimersByTimeAsync(600_000);
    expect(loads).toBe(3);
  });

  it("Off loads once at open, then never", async () => {
    let loads = 0;
    pollGrindStatus(async () => void (loads += 1), 0);
    await vi.advanceTimersByTimeAsync(600_000);
    expect(loads).toBe(1);
  });

  it("a tick while a load is running is skipped", async () => {
    const slow = deferred<void>();
    let loads = 0;
    const poll = pollGrindStatus(() => {
      loads += 1;
      return loads === 1 ? slow.promise : Promise.resolve();
    }, 30);
    await vi.advanceTimersByTimeAsync(90_000);
    expect(loads).toBe(1);
    slow.resolve();
    await vi.advanceTimersByTimeAsync(30_000);
    expect(loads).toBe(2);
    poll.stop();
  });

  it("refresh now loads at once and restarts the interval", async () => {
    let loads = 0;
    const poll = pollGrindStatus(async () => void (loads += 1), 60);
    await vi.advanceTimersByTimeAsync(50_000);
    poll.refreshNow();
    expect(loads).toBe(2);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(loads).toBe(2);
    await vi.advanceTimersByTimeAsync(50_000);
    expect(loads).toBe(3);
    poll.stop();
  });
});

describe("scope change and a failed load", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a late answer for the earlier scope never replaces the new report; a failure keeps it beside the error", async () => {
    const reportA = { ...mock, goal: "M1", scope: { ...mock.scope, rule: "until M1" } };
    const reportB = { ...mock, goal: "M2", scope: { ...mock.scope, rule: "under M2: its subtree" } };
    const pending = new Map<string, ReturnType<typeof deferred<Response>>>();
    const { fetchImpl } = recordingFetch((url) => {
      const d = deferred<Response>();
      pending.set(url, d);
      return d.promise;
    });
    let state: GrindStatusState = requestScope({ requested: "", report: null, error: null }, A);
    let scope = A;
    const poll = pollGrindStatus(async () => {
      const requested = scope;
      const r = await loadGrindStatus(fetchImpl, requested);
      state = applyGrindStatus(state, grindStatusUrl(requested), r);
    }, 60);
    scope = B;
    state = requestScope(state, B);
    poll.refreshNow();
    pending.get(grindStatusUrl(B))!.resolve(json(reportB, 200));
    await vi.advanceTimersByTimeAsync(0);
    pending.get(grindStatusUrl(A))!.resolve(json(reportA, 200));
    await vi.advanceTimersByTimeAsync(0);
    expect(state.report?.goal).toBe("M2");
    expect(state.error).toBeNull();

    await vi.advanceTimersByTimeAsync(60_000);
    pending.get(grindStatusUrl(B))!.resolve(json({ detail: "no node M2" }, 400));
    await vi.advanceTimersByTimeAsync(0);
    expect(state.report?.goal).toBe("M2");
    expect(state.report?.scope.rule).toBe("under M2: its subtree");
    expect(state.error).toBe("no node M2");
    poll.stop();
  });
});

describe("lastUpdatedText", () => {
  it("the time of generated_at and its age, which grows after a failed load", () => {
    const now = new Date(Date.parse(mock.generated_at) + 12_000);
    const time = new Date(mock.generated_at).toLocaleTimeString();
    expect(lastUpdatedText(mock, now)).toBe(`Last updated ${time} (12 s ago)`);
    const failed = applyGrindStatus({ requested: "u", report: mock, error: null }, "u", { kind: "unavailable" });
    expect(failed.error).toBe("the server does not provide the status");
    expect(lastUpdatedText(failed.report!, new Date(now.getTime() + 180_000))).toBe(
      `Last updated ${time} (3 min ago)`,
    );
  });
});

describe("grindStatusSections", () => {
  it("every section in the CLI's order, the server's text unchanged", () => {
    const sections = grindStatusSections(mock);
    expect(sections.map((s) => s.title)).toEqual([
      "Held (1)",
      "Active (1)",
      "Ready (1)",
      "Waiting (1)",
      "Finished, awaiting merge (1)",
      "Not pickable (1)",
      "Estimate",
      "Decisions waiting on a person",
      "Decision handoff 1",
      "Open brainstorm sessions (1)",
      "Live sessions (1)",
      "Missing",
    ]);
    const byTitle = Object.fromEntries(sections.map((s) => [s.title, s.lines]));
    expect(byTitle["Decisions waiting on a person"]).toEqual([
      "D1 [decision] node M1.4 (shared ledger), needed-by -",
      "  Pick the parser",
      "  why now: M1.1 cannot start without it",
      "  options: yaml (one more dependency); json (no comments)",
      "  recommendation: yaml — people edit these files by hand",
      "  default if unanswered: json after the deadline",
      "  pros/cons: not recorded: the decisions schema has no field for them",
      "outside scope: D2 node M2.1: Somewhere else",
      "held M1.2: open gate M1.20 among its unmet dependencies",
      "  next: `specy-road set-gate-status M1.20 --status Complete`",
      "  no options recorded (not a ledger entry)",
    ]);
    expect(byTitle["Decision handoff 1"]).toEqual(mock.groups![0].lines);
    expect(byTitle["Decision handoff 1"].at(-1)).toContain(`--expect ${mock.groups![0].request_digest}`);
    expect(byTitle["Missing"]).toEqual([
      "D1: needed_by",
      "work/brainstorm-broken.yaml: unreadable: cannot read work/brainstorm-broken.yaml: while parsing a flow node",
    ]);
    expect(byTitle["Active (1)"]).toEqual(["M1.3 Leaf M1.3: review waiting; worker w-0001 (claude-code, starting)"]);
  });
});

describe("StatusModal source", () => {
  it("styles only with classes the loaded stylesheet defines, and shows section text with its line breaks", () => {
    const classes = [...modalSource.matchAll(/className="([^"]+)"/g)].flatMap((m) => m[1].split(/\s+/));
    expect(classes.length).toBeGreaterThan(0);
    for (const c of classes) expect(shippedCss, c).toContain(`.${c}`);
    expect(modalSource).toContain('whiteSpace: "pre-wrap"');
    expect(modalSource).toContain('s.lines.join("\\n")');
  });

  it("applies an Until or Under edit from the change handler, not on blur or Enter", () => {
    expect(modalSource).toMatch(/onChange=\{\(e\) => changeScope\(key, e\.target\.value\)\}/);
    expect(modalSource).not.toMatch(/onBlur|onKeyDown/);
  });
});

describe("rendered Status window", () => {
  it.each([
    ["both empty", {}],
    [
      "whitespace only",
      {
        [BROWSER_PREF_KEYS.grindStatusUntil]: "  ",
        [BROWSER_PREF_KEYS.grindStatusUnder]: "\t",
      },
    ],
  ])("a %s scope shows the prompt in neutral text and sends no request", async (_label, prefs) => {
    const seen = await renderStatus(prefs);
    try {
      expect(seen.body.textContent).toContain(GRIND_SCOPE_PROMPT);
      const prompt = smallestElementWithText(seen.body, GRIND_SCOPE_PROMPT);
      expect(prompt).not.toBeNull();
      expect(carriesErrorColor(prompt)).toBe(false);
      expect(seen.requests.filter((url) => url.includes("/api/grind-status"))).toEqual([]);
    } finally {
      await seen.cleanup();
    }
  });

  it.each([
    ["Until", BROWSER_PREF_KEYS.grindStatusUntil, "M1", "/api/grind-status?until=M1"],
    ["Under", BROWSER_PREF_KEYS.grindStatusUnder, "M2", "/api/grind-status?under=M2"],
  ])("an %s scope sends that request and does not show the prompt", async (_label, key, value, url) => {
    const seen = await renderStatus({ [key]: value });
    try {
      expect(seen.requests).toContain(url);
      expect(seen.body.textContent).not.toContain(GRIND_SCOPE_PROMPT);
    } finally {
      await seen.cleanup();
    }
  });
});

describe("publishedCommitText", () => {
  it("shows the short sha, the branch and whether the response says it was pushed", () => {
    expect(publishedCommitText({ commit_sha: "abc1234", branch: "main", pushed: true })).toBe(
      "Committed abc1234 on main and pushed.",
    );
    expect(publishedCommitText({ commit_sha: "abc1234", branch: "main", pushed: false })).toBe(
      "Committed abc1234 on main; not pushed.",
    );
    expect(publishedCommitText({ commit_sha: "  ", branch: null })).toBe(
      "Committed — on —; push was not in the response.",
    );
  });
});

type StatusStyle = { color: string; setProperty: (name: string, value: string) => void };

function statusStyle(): StatusStyle {
  const values = new Map<string, string>();
  const api = {
    setProperty(name: string, value: string) {
      values.set(name, value);
    },
    getPropertyValue(name: string) {
      return values.get(name) ?? "";
    },
  };
  return new Proxy(api, {
    get(target, prop) {
      if (prop === "setProperty" || prop === "getPropertyValue") return target[prop].bind(target);
      return typeof prop === "string" ? (values.get(prop) ?? "") : undefined;
    },
    set(_target, prop, value) {
      if (typeof prop === "string") values.set(prop, String(value));
      return true;
    },
  }) as unknown as StatusStyle;
}

/** Enough of a document for React to mount the Status window in this Node test. */
class StatusNode {
  nodeType = 1;
  nodeName = "DIV";
  nodeValue: string | null = null;
  parentNode: StatusNode | null = null;
  ownerDocument: StatusNode | null = null;
  childNodes: StatusNode[] = [];
  attrs = new Map<string, string>();
  style = statusStyle();
  namespaceURI: string | null = "http://www.w3.org/1999/xhtml";
  value = "";
  selected = false;
  disabled = false;
  defaultSelected = false;

  get tagName() {
    return this.nodeName;
  }
  get firstChild() {
    return this.childNodes[0] ?? null;
  }
  get lastChild() {
    return this.childNodes[this.childNodes.length - 1] ?? null;
  }
  get nextSibling(): StatusNode | null {
    const kids = this.parentNode?.childNodes ?? [];
    const i = kids.indexOf(this);
    return i >= 0 ? (kids[i + 1] ?? null) : null;
  }
  get parentElement(): StatusNode | null {
    return this.parentNode?.nodeType === 1 ? this.parentNode : null;
  }
  get options(): StatusNode[] {
    const opts: StatusNode[] = [];
    const walk = (el: StatusNode) => {
      for (const child of el.childNodes) {
        if (child.nodeType !== 1) continue;
        if (child.nodeName === "OPTION") opts.push(child);
        else walk(child);
      }
    };
    walk(this);
    return opts;
  }
  get className() {
    return this.attrs.get("class") ?? "";
  }
  set className(value: string) {
    this.attrs.set("class", value);
  }
  get textContent(): string {
    if (this.nodeType === 3 || this.nodeType === 8) return this.nodeValue ?? "";
    return this.childNodes.map((child) => child.textContent).join("");
  }
  set textContent(value: string) {
    this.childNodes = [];
    if (value) this.appendChild(this.makeText(value));
  }
  setAttribute(name: string, value: string) {
    this.attrs.set(name, String(value));
  }
  setAttributeNS(_ns: string, name: string, value: string) {
    this.setAttribute(name, value);
  }
  getAttribute(name: string) {
    return this.attrs.has(name) ? this.attrs.get(name)! : null;
  }
  removeAttribute(name: string) {
    this.attrs.delete(name);
  }
  appendChild<T extends StatusNode>(child: T): T {
    child.parentNode?.removeChild(child);
    child.parentNode = this;
    child.ownerDocument = this.nodeType === 9 ? this : this.ownerDocument;
    this.childNodes.push(child);
    return child;
  }
  insertBefore<T extends StatusNode>(child: T, before: StatusNode | null): T {
    if (!before) return this.appendChild(child);
    child.parentNode?.removeChild(child);
    child.parentNode = this;
    child.ownerDocument = this.nodeType === 9 ? this : this.ownerDocument;
    const i = this.childNodes.indexOf(before);
    if (i < 0) this.childNodes.push(child);
    else this.childNodes.splice(i, 0, child);
    return child;
  }
  removeChild<T extends StatusNode>(child: T): T {
    const i = this.childNodes.indexOf(child);
    if (i >= 0) this.childNodes.splice(i, 1);
    child.parentNode = null;
    return child;
  }
  addEventListener() {
    return undefined;
  }
  removeEventListener() {
    return undefined;
  }
  focus() {
    return undefined;
  }
  contains(node: StatusNode | null): boolean {
    let cur = node;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
  }
  createElement(name: string) {
    const el = new StatusNode();
    el.nodeName = name.toUpperCase();
    el.ownerDocument = this.nodeType === 9 ? this : this.ownerDocument;
    return el;
  }
  createElementNS(_ns: string, name: string) {
    return this.createElement(name);
  }
  createTextNode(value: string) {
    return this.makeText(value);
  }
  createComment(value: string) {
    const text = this.makeText(value);
    text.nodeType = 8;
    text.nodeName = "#comment";
    return text;
  }
  private makeText(value: string) {
    const text = new StatusNode();
    text.nodeType = 3;
    text.nodeName = "#text";
    text.nodeValue = value;
    text.ownerDocument = this.nodeType === 9 ? this : this.ownerDocument;
    return text;
  }
}

function smallestElementWithText(root: StatusNode, text: string): StatusNode | null {
  let found: StatusNode | null = null;
  const walk = (el: StatusNode) => {
    if (el.nodeType !== 1 || !el.textContent.includes(text)) return;
    found = el;
    for (const child of el.childNodes) walk(child);
  };
  walk(root);
  return found;
}

/** The error colour is the inline `var(--bar-blocked)` the refusal uses. */
function carriesErrorColor(el: StatusNode | null): boolean {
  let cur = el;
  while (cur) {
    const color = cur.style.color;
    const attr = cur.getAttribute("style") ?? "";
    if (color.includes("--bar-blocked") || attr.includes("--bar-blocked")) return true;
    cur = cur.parentElement;
  }
  return false;
}

function installStatusDocument(prefs: Record<string, string>) {
  const doc = new StatusNode();
  doc.nodeType = 9;
  doc.nodeName = "#document";
  doc.ownerDocument = doc;
  const html = doc.createElement("html");
  const head = doc.createElement("head");
  const body = doc.createElement("body");
  doc.appendChild(html);
  html.appendChild(head);
  html.appendChild(body);
  const stored = new Map(Object.entries(prefs));
  const localStorage = {
    getItem: (key: string) => (stored.has(key) ? stored.get(key)! : null),
    setItem: (key: string, value: string) => {
      stored.set(key, String(value));
    },
    removeItem: (key: string) => {
      stored.delete(key);
    },
    clear: () => stored.clear(),
  };
  const win = {
    document: doc,
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    localStorage,
    innerWidth: 1200,
    innerHeight: 800,
    navigator: { userAgent: "vitest", platform: "Linux" },
    getComputedStyle: () => statusStyle(),
    requestAnimationFrame: (cb: (time: number) => void) => setTimeout(() => cb(Date.now()), 0),
    cancelAnimationFrame: (id: ReturnType<typeof setTimeout>) => clearTimeout(id),
    addEventListener() {
      return undefined;
    },
    removeEventListener() {
      return undefined;
    },
    HTMLIFrameElement: class HTMLIFrameElement {},
  };
  Object.assign(doc, {
    body,
    head,
    documentElement: html,
    defaultView: win,
    activeElement: body,
  });
  const previous = new Map<string, unknown>();
  const g = globalThis as unknown as Record<string, unknown>;
  for (const [key, value] of [
    ["window", win],
    ["document", doc],
    ["navigator", win.navigator],
    ["localStorage", localStorage],
    ["getComputedStyle", win.getComputedStyle],
    ["requestAnimationFrame", win.requestAnimationFrame],
    ["cancelAnimationFrame", win.cancelAnimationFrame],
    ["IS_REACT_ACT_ENVIRONMENT", true],
  ] as const) {
    previous.set(key, g[key]);
    try {
      g[key] = value;
    } catch {
      Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
    }
    if (g[key] !== value) {
      Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
    }
  }
  return {
    doc: doc as StatusNode & { body: StatusNode },
    restore() {
      for (const [key, value] of previous) {
        if (value === undefined) delete g[key];
        else g[key] = value;
      }
    },
  };
}

async function renderStatus(prefs: Record<string, string>) {
  const requests: string[] = [];
  const previousFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    requests.push(String(input));
    return new Response(JSON.stringify(mock), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  const installed = installStatusDocument(prefs);
  const host = installed.doc.createElement("div");
  installed.doc.body.appendChild(host);
  const root: Root = createRoot(host as unknown as Element);
  await act(async () => {
    root.render(createElement(StatusModal, { onClose: () => undefined, repoId: null }));
  });
  return {
    requests,
    body: installed.doc.body,
    cleanup: async () => {
      await act(async () => {
        root.unmount();
      });
      globalThis.fetch = previousFetch;
      installed.restore();
    },
  };
}
