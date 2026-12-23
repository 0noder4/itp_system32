import { displayText } from "@/lib/sheets/format";
import type { SheetColumn, SheetRow } from "@/lib/sheets/types";

/** Approx. glyph width fallbacks for SSR (no canvas). */
const CHAR_PX = 7.4;
const HEADER_CHAR_PX = 8.2;
/** Horizontal cell padding + sort/edit chrome. */
const PAD_PX = 24;
const HEADER_PAD_PX = 16;
const EDIT_DOT_PX = 14;
const INFO_ICON_PX = 16;
const SORT_ICON_PX = 14;

/** Canvas font measurement cache (browser only). */
let measureCtx: CanvasRenderingContext2D | null | undefined;
let cachedFontFamily: string | null = null;

function getMeasureCtx(): CanvasRenderingContext2D | null {
  if (typeof document === "undefined") return null;
  if (measureCtx !== undefined) return measureCtx;
  try {
    const canvas = document.createElement("canvas");
    measureCtx = canvas.getContext("2d");
  } catch {
    measureCtx = null;
  }
  return measureCtx;
}

function getFontFamily(): string {
  if (cachedFontFamily) return cachedFontFamily;
  if (typeof window !== "undefined" && typeof document !== "undefined" && document.body) {
    try {
      const fam = window.getComputedStyle(document.body).fontFamily;
      if (fam) {
        cachedFontFamily = fam;
        return fam;
      }
    } catch {
      /* ignore */
    }
  }
  return "ui-sans-serif, system-ui, sans-serif";
}

function measureStringPx(text: string, weight: 400 | 500, fallbackCharPx: number): number {
  if (!text) return 0;
  const ctx = getMeasureCtx();
  if (!ctx) {
    return text.length * fallbackCharPx;
  }
  ctx.font = `${weight} 14px ${getFontFamily()}`;
  return ctx.measureText(text).width * 1.04 + 4;
}

function measureCellPx(text: string): number {
  return measureStringPx(text, 400, CHAR_PX);
}

function measureHeaderPx(text: string): number {
  return measureStringPx(text, 500, HEADER_CHAR_PX);
}

function fitsInTwoLines(words: string[], maxPx: number): boolean {
  let line = "";
  let linesUsed = 1;
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (measureHeaderPx(candidate) <= maxPx) {
      line = candidate;
    } else {
      linesUsed += 1;
      if (linesUsed > 2) return false;
      line = word;
      if (measureHeaderPx(word) > maxPx) return false;
    }
  }
  return true;
}

function computeTwoLineTextPx(words: string[], oneLineTextPx: number): number {
  const minWordPx = Math.max(...words.map((w) => measureHeaderPx(w)), 0);
  let lo = Math.ceil(minWordPx);
  let hi = Math.ceil(oneLineTextPx);
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (fitsInTwoLines(words, mid)) {
      hi = mid;
    } else {
      lo = mid + 1;
    }
  }
  return lo + 4;
}

export const COLUMN_WIDTH_MIN = 48;
export const COLUMN_WIDTH_MAX = 640;

/** One store per sheet — shared columns keep the same width across tabs. */
export function widthsStorageKey(sheet: string) {
  return `sheets:widths:${sheet}`;
}

function legacyWidthsStorageKey(sheet: string, tab: string) {
  return `sheets:widths:${sheet}:${tab}`;
}

function parseWidthMap(raw: string | null): Record<string, number> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const out: Record<string, number> = {};
    for (const [key, value] of Object.entries(parsed)) {
      if (typeof value === "number" && Number.isFinite(value)) {
        out[key] = Math.min(COLUMN_WIDTH_MAX, Math.max(COLUMN_WIDTH_MIN, Math.round(value)));
      }
    }
    return out;
  } catch {
    return {};
  }
}

export function readStoredWidths(sheet: string, tab?: string): Record<string, number> {
  if (typeof window === "undefined") return {};
  try {
    const sheetLevel = parseWidthMap(window.localStorage.getItem(widthsStorageKey(sheet)));
    // One-time merge of older per-tab keys so work on "Główny" is not lost.
    if (tab) {
      const legacy = parseWidthMap(window.localStorage.getItem(legacyWidthsStorageKey(sheet, tab)));
      if (Object.keys(legacy).length > 0) {
        const merged = { ...legacy, ...sheetLevel };
        writeStoredWidths(sheet, merged);
        window.localStorage.removeItem(legacyWidthsStorageKey(sheet, tab));
        return merged;
      }
    }
    return sheetLevel;
  } catch {
    return {};
  }
}

export function writeStoredWidths(sheet: string, widths: Record<string, number>) {
  if (typeof window === "undefined") return;
  try {
    if (Object.keys(widths).length === 0) {
      window.localStorage.removeItem(widthsStorageKey(sheet));
      return;
    }
    window.localStorage.setItem(widthsStorageKey(sheet), JSON.stringify(widths));
  } catch {
    /* ignore quota / private mode */
  }
}

const MIN_BY_KIND: Record<string, number> = {
  bool: 56,
  number: 56,
  time: 64,
  date: 88,
  file_link: 88,
  select: 72,
  user_select: 96,
  text: 56,
  longtext: 120,
};

const MAX_BY_KIND: Record<string, number> = {
  bool: 72,
  number: 120,
  time: 100,
  date: 110,
  file_link: 210,
  select: 200,
  user_select: 180,
  text: 280,
  longtext: 320,
};

function maxLinePx(lines: string[], measure: (line: string) => number): number {
  if (lines.length === 0) return 0;
  return Math.max(...lines.map((line) => measure(line)), 0);
}

function measureText(text: string, extra = 0): number {
  if (!text) return 0;
  const px = maxLinePx(text.split("\n"), measureCellPx);
  if (px <= 0) return 0;
  return Math.ceil(px) + PAD_PX + extra;
}

function measureHeader(col: SheetColumn, contentWidth: number): number {
  if (!col.label) return 0;
  const chrome =
    HEADER_PAD_PX +
    SORT_ICON_PX +
    (col.editable ? EDIT_DOT_PX : 0) +
    (col.is_custom && col.help ? INFO_ICON_PX : 0);

  if (col.label.includes("\n")) {
    const px = maxLinePx(col.label.split("\n"), measureHeaderPx);
    return Math.ceil(px) + chrome;
  }

  const oneLineTextPx = measureHeaderPx(col.label);
  const oneLineTotal = Math.ceil(oneLineTextPx) + chrome;
  const words = col.label.trim().split(/\s+/);
  if (words.length >= 2 && oneLineTotal > 110) {
    const twoLineTextPx = computeTwoLineTextPx(words, oneLineTextPx);
    const twoLineTotal = Math.ceil(twoLineTextPx) + chrome;
    return Math.min(oneLineTotal, Math.max(twoLineTotal, contentWidth));
  }
  return oneLineTotal;
}

/**
 * Fit each column to the wider of multi-line header vs cell contents.
 * Only cell contents are clamped by kind so long notes don't explode,
 * while headers always fit cleanly (wrapping multi-word labels to 2 lines when helpful).
 */
export function fitColumnWidths(columns: SheetColumn[], rows: SheetRow[]): number[] {
  return columns.map((col) => {
    const min = MIN_BY_KIND[col.kind] ?? 56;
    const max = MAX_BY_KIND[col.kind] ?? 280;

    let content = 0;
    for (const row of rows) {
      content = Math.max(content, measureText(displayText(col, row.cells[col.key])));
    }

    const boundedContent = Math.min(max, content);
    const header = measureHeader(col, boundedContent);
    // Empty sheet: lean on header, allow backend hint as a mild floor for name-like cols.
    const emptyFloor =
      rows.length === 0 ? Math.min(max, col.width, Math.max(header, min + 24)) : 0;

    const raw = Math.max(min, header, boundedContent, emptyFloor);
    return Math.min(COLUMN_WIDTH_MAX, raw);
  });
}

/** Flat header for CSV / clipboard (newlines → space). */
export function flatColumnLabel(label: string): string {
  return label.replace(/\n+/g, " ").replace(/\s+/g, " ").trim();
}
