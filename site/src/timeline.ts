// The period timeline (ADR 0037): one track with two handles, the start
// (base year) and the end (comparison year). Each handle carries its year,
// the dark span between them can be dragged to slide the whole period,
// and a press on the bare track moves the nearer handle there.
//
// The handles are plain elements with the ARIA slider role rather than
// native range inputs: two native inputs on one track need tricks to let
// either be grabbed, and cannot be told not to cross.

/** Where a year sits on the track, from 0 at the first year to 1 at the last. */
export function fractionOf(years: readonly number[], year: number): number {
  const first = years[0] ?? year;
  const last = years[years.length - 1] ?? year;
  return last === first ? 0 : (year - first) / (last - first);
}

/** The year with data nearest to a position on the track (0 to 1, clamped). */
export function yearAtFraction(years: readonly number[], fraction: number): number {
  const first = years[0] ?? 0;
  const last = years[years.length - 1] ?? first;
  const target = first + Math.min(1, Math.max(0, fraction)) * (last - first);
  let best = first;
  for (const year of years) if (Math.abs(year - target) < Math.abs(best - target)) best = year;
  return best;
}

/** A year moved by `steps` positions in the list of years, kept within [low, high]. */
export function stepYear(years: readonly number[], year: number, steps: number, low: number, high: number): number {
  const i = years.indexOf(year);
  const moved = years[Math.min(years.length - 1, Math.max(0, i + steps))] ?? year;
  return Math.min(high, Math.max(low, moved));
}

/**
 * The period slid by `delta` years, keeping its length. It stops at the
 * ends of the track, and each end snaps to a year with data.
 */
export function slidePeriod(
  years: readonly number[],
  base: number,
  comparison: number,
  delta: number,
): [number, number] {
  const first = years[0] ?? base;
  const last = years[years.length - 1] ?? comparison;
  const length = comparison - base;
  const start = Math.min(last - length, Math.max(first, base + delta));
  const snap = (year: number) => yearAtFraction(years, fractionOf(years, year));
  const newBase = snap(start);
  const newComparison = snap(newBase + length);
  return newComparison >= newBase ? [newBase, newComparison] : [newBase, newBase];
}

/** Play's pace: how long each step shows, and how much of it the colours take to change. */
export interface PlayPace {
  stepMs: number;
  tweenMs: number;
}

/**
 * The pace of Play for a run of `steps` years. A run of a few steps (Italy's
 * census years) gets up to 2.2 seconds a step, so a map full of provinces can
 * be read before it changes; a long yearly run goes faster, down to 0.3
 * seconds, so it doesn't drag. The colours change in the first part of each
 * step and then hold.
 */
export function playPace(steps: number): PlayPace {
  const stepMs = Math.round(Math.min(2200, Math.max(300, 16_000 / Math.max(1, steps))));
  return { stepMs, tweenMs: Math.round(Math.min(900, stepMs * 0.55)) };
}

/** The decades to mark under the track: 1950, 1960, … within the years. */
export function decadeTicks(years: readonly number[]): number[] {
  const first = years[0];
  const last = years[years.length - 1];
  if (first === undefined || last === undefined) return [];
  const ticks: number[] = [];
  for (let year = Math.ceil(first / 10) * 10; year <= last; year += 10) ticks.push(year);
  return ticks;
}

type Drag = { kind: "start" | "end" } | { kind: "span"; fromYear: number; base: number; comparison: number };

/** The timeline's elements, built inside `root`, and its pointer and keyboard handling. */
export class Timeline {
  private base = 0;
  private comparison = 0;
  private readonly track: HTMLElement;
  private readonly span: HTMLElement;
  private readonly start: HTMLElement;
  private readonly end: HTMLElement;
  private drag: Drag | null = null;

  constructor(
    root: HTMLElement,
    private readonly years: readonly number[],
    /** Called when the visitor moves the period; `ending` is true once a drag is over. */
    private readonly onChange: (base: number, comparison: number, ending: boolean) => void,
  ) {
    this.track = element("div", "tl-track");
    this.span = element("div", "tl-span");
    this.start = handle("tl-start");
    this.end = handle("tl-end");
    this.track.append(this.span, this.start, this.end);
    const ticks = element("div", "tl-ticks");
    ticks.setAttribute("aria-hidden", "true");
    for (const year of decadeTicks(years)) {
      const tick = element("span", "tl-tick");
      tick.textContent = String(year);
      tick.style.left = `${fractionOf(years, year) * 100}%`;
      ticks.append(tick);
    }
    root.replaceChildren(this.track, ticks);
    this.track.addEventListener("pointerdown", (event) => this.pointerDown(event));
    this.track.addEventListener("pointermove", (event) => this.pointerMove(event));
    this.track.addEventListener("pointerup", () => this.pointerUp());
    this.track.addEventListener("pointercancel", () => this.pointerUp());
    this.start.addEventListener("keydown", (event) => this.key(event, "start"));
    this.end.addEventListener("keydown", (event) => this.key(event, "end"));
  }

  /** Show a period, and name the handles for screen readers. */
  set(base: number, comparison: number, labels: { start: string; end: string }): void {
    this.base = base;
    this.comparison = comparison;
    const a = fractionOf(this.years, base) * 100;
    const b = fractionOf(this.years, comparison) * 100;
    this.span.style.left = `${a}%`;
    this.span.style.width = `${b - a}%`;
    const first = this.years[0] ?? base;
    const last = this.years[this.years.length - 1] ?? comparison;
    for (const [node, year, label, low, high] of [
      [this.start, base, labels.start, first, comparison],
      [this.end, comparison, labels.end, base, last],
    ] as const) {
      node.style.left = `${node === this.start ? a : b}%`;
      (node.firstElementChild as HTMLElement).textContent = String(year);
      node.setAttribute("aria-label", label);
      node.setAttribute("aria-valuenow", String(year));
      node.setAttribute("aria-valuemin", String(low));
      node.setAttribute("aria-valuemax", String(high));
    }
    // Where the handles meet, the end stays on top: it is the one Play moves.
    this.start.style.zIndex = base === comparison && comparison === last ? "3" : "2";
  }

  private yearAt(clientX: number): number {
    const box = this.track.getBoundingClientRect();
    return yearAtFraction(this.years, (clientX - box.left) / Math.max(1, box.width));
  }

  private pointerDown(event: PointerEvent): void {
    if (event.button !== 0) return;
    const target = event.target as Element;
    const year = this.yearAt(event.clientX);
    if (target.closest(".tl-start")) this.drag = { kind: "start" };
    else if (target.closest(".tl-end")) this.drag = { kind: "end" };
    else if (target.closest(".tl-span") && this.comparison > this.base) {
      this.drag = { kind: "span", fromYear: year, base: this.base, comparison: this.comparison };
    } else {
      // The bare track: the nearer handle jumps there and follows the pointer.
      const nearStart = Math.abs(year - this.base) < Math.abs(year - this.comparison) || year < this.base;
      this.drag = { kind: nearStart ? "start" : "end" };
      this.moveTo(year);
    }
    this.track.setPointerCapture(event.pointerId);
    this.track.classList.add("dragging");
    (this.drag.kind === "end" ? this.end : this.start).focus({ preventScroll: true });
    event.preventDefault();
  }

  private pointerMove(event: PointerEvent): void {
    if (this.drag === null) return;
    const year = this.yearAt(event.clientX);
    if (this.drag.kind === "span") {
      const [base, comparison] = slidePeriod(this.years, this.drag.base, this.drag.comparison, year - this.drag.fromYear);
      if (base !== this.base || comparison !== this.comparison) this.onChange(base, comparison, false);
    } else this.moveTo(year);
  }

  private pointerUp(): void {
    if (this.drag === null) return;
    this.drag = null;
    this.track.classList.remove("dragging");
    this.onChange(this.base, this.comparison, true);
  }

  /** Move the dragged handle to `year`, stopping at the other handle. */
  private moveTo(year: number): void {
    if (this.drag?.kind === "start") {
      const base = Math.min(year, this.comparison);
      if (base !== this.base) this.onChange(base, this.comparison, false);
    } else if (this.drag?.kind === "end") {
      const comparison = Math.max(year, this.base);
      if (comparison !== this.comparison) this.onChange(this.base, comparison, false);
    }
  }

  private key(event: KeyboardEvent, which: "start" | "end"): void {
    const steps: Record<string, number> = {
      ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -10, PageUp: 10,
      Home: -Infinity, End: Infinity,
    };
    const step = steps[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const first = this.years[0] ?? this.base;
    const last = this.years[this.years.length - 1] ?? this.comparison;
    const count = Number.isFinite(step) ? step : step * this.years.length;
    const clamp = (n: number) => Math.max(-this.years.length, Math.min(this.years.length, n));
    if (which === "start") {
      this.onChange(stepYear(this.years, this.base, clamp(count), first, this.comparison), this.comparison, true);
    } else {
      this.onChange(this.base, stepYear(this.years, this.comparison, clamp(count), this.base, last), true);
    }
  }
}

function element(tag: string, className: string): HTMLElement {
  const node = document.createElement(tag);
  node.className = className;
  return node;
}

/** A handle: a focusable slider with its year written in a label above it. */
function handle(className: string): HTMLElement {
  const node = element("div", `tl-handle ${className}`);
  node.setAttribute("role", "slider");
  node.tabIndex = 0;
  node.append(element("span", "tl-year"));
  return node;
}
