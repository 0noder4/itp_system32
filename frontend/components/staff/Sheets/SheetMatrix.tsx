"use client";

import React from "react";
import { GripVertical, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { getUserType, hasStaffRole } from "@/lib/auth";
import {
  MATRIX_COMMENT_COLUMN,
  commentCountKey,
  type CommentTarget,
} from "@/lib/sheets/comments";
import type {
  MatrixCandidate,
  MatrixCandidateReason,
  MatrixPlacement,
  SheetColumn,
  SheetMatrixMeta,
  SheetRow,
  SheetTabPayload,
} from "@/lib/sheets/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  CommentCornerButton,
  SheetCellCommentsDialog,
} from "./SheetCellComments";

const SLOT_KEYS = ["14-16", "16-18", "18-20", "20-22", "NO"] as const;
const STANDARD_SLOTS = new Set<string>(["14-16", "16-18", "18-20", "20-22"]);

const REASON_LABEL: Record<MatrixCandidate["reason"], string> = {
  missing_day: "brak dnia",
  other_day: "inny dzień",
  missing_slot: "brak slotu",
  bad_slot: "nietypowy slot",
};

interface DragState {
  companyId: number;
  source: "candidates" | string;
  sourceIndex: number | null;
}

type DropTarget =
  | { kind: "slot"; slot: string; gapIndex: number }
  | { kind: "unassign" };

function slotFromColumnKey(key: string): string | null {
  if (!key.startsWith("matrix.slot.")) return null;
  return key.slice("matrix.slot.".length);
}

function matchesSearch(
  item: { name: string; make: string | null; registration: string | null; label?: string },
  query: string
): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [item.name, item.make ?? "", item.registration ?? "", item.label ?? ""].some((part) =>
    part.toLowerCase().includes(q)
  );
}

function findEntry(
  meta: SheetMatrixMeta,
  companyId: number
): MatrixPlacement | null {
  for (const key of Object.keys(meta.placements)) {
    const hit = (meta.placements[key] ?? []).find((item) => item.company_id === companyId);
    if (hit) return hit;
  }
  return meta.candidates.find((item) => item.company_id === companyId) ?? null;
}

function applyOptimisticMove(
  baseMeta: SheetMatrixMeta,
  companyId: number,
  targetSlot: string | null,
  insertIndex: number | null
): SheetMatrixMeta {
  const entry = findEntry(baseMeta, companyId);
  if (!entry) return baseMeta;

  const nextPlacements: Record<string, MatrixPlacement[]> = {};
  for (const key of Object.keys(baseMeta.placements)) {
    nextPlacements[key] = (baseMeta.placements[key] ?? []).filter(
      (item) => item.company_id !== companyId
    );
  }

  let nextCandidates = baseMeta.candidates.filter((item) => item.company_id !== companyId);

  if (targetSlot === null) {
    const resetEntry: MatrixCandidate = {
      ...entry,
      arrival_day: null,
      slot: null,
      order: null,
      reason: "missing_day",
    };
    nextCandidates = [...nextCandidates, resetEntry].sort((a, b) =>
      a.name.localeCompare(b.name, "pl", { sensitivity: "base" })
    );
  } else {
    const existingCustomSlot =
      targetSlot === "NO" &&
      entry.arrival_day === baseMeta.day &&
      entry.slot &&
      !STANDARD_SLOTS.has(entry.slot)
        ? entry.slot
        : null;
    const updatedSlot = targetSlot === "NO" ? existingCustomSlot : targetSlot;
    const updatedEntry: MatrixPlacement = {
      ...entry,
      arrival_day: baseMeta.day,
      slot: updatedSlot,
    };
    const bucket = [...(nextPlacements[targetSlot] ?? [])];
    const idx =
      insertIndex === null
        ? bucket.length
        : Math.max(0, Math.min(insertIndex, bucket.length));
    bucket.splice(idx, 0, updatedEntry);
    nextPlacements[targetSlot] = bucket;

    if (targetSlot === "NO") {
      const reason: MatrixCandidateReason = updatedSlot ? "bad_slot" : "missing_slot";
      nextCandidates = [
        ...nextCandidates,
        {
          ...updatedEntry,
          reason,
        },
      ].sort((a, b) => a.name.localeCompare(b.name, "pl", { sensitivity: "base" }));
    }
  }

  const placedCount = Object.values(nextPlacements).reduce(
    (sum, list) => sum + list.length,
    0
  );

  return {
    ...baseMeta,
    placed_count: placedCount,
    placements: nextPlacements,
    candidates: nextCandidates,
  };
}

function DropLine() {
  return <div className="my-0.5 h-1 rounded-full bg-sky-500 transition-all" aria-hidden />;
}

/**
 * Montage schedule: column board with single "+ przypisz" per column,
 * unlimited column height, and mouse drag-and-drop between columns,
 * within a column (persisted order), and back to "Do ustawienia".
 */
export function SheetMatrix({
  columns,
  meta,
  sheetKey,
  tabKey,
  commentCounts = {},
  searchQuery = "",
  onChanged,
  onPayloadUpdated,
}: {
  columns: SheetColumn[];
  rows: SheetRow[];
  meta: SheetMatrixMeta | undefined;
  sheetKey: string;
  tabKey: string;
  commentCounts?: Record<string, number>;
  searchQuery?: string;
  onChanged: () => void;
  onPayloadUpdated?: (payload: SheetTabPayload) => void;
}) {
  const [optimisticMeta, setOptimisticMeta] = React.useState<SheetMatrixMeta | null>(null);
  const [openPickerSlot, setOpenPickerSlot] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const busyRef = React.useRef(false);
  const [dragItem, setDragItem] = React.useState<DragState | null>(null);
  const dragItemRef = React.useRef<DragState | null>(null);
  const [dropTarget, setDropTarget] = React.useState<DropTarget | null>(null);
  const dropTargetRef = React.useRef<DropTarget | null>(null);

  const [commentTarget, setCommentTarget] = React.useState<CommentTarget | null>(null);
  const [commentCurrentValue, setCommentCurrentValue] = React.useState<string | null>(null);
  const [commentsOpen, setCommentsOpen] = React.useState(false);

  React.useEffect(() => {
    setOptimisticMeta(null);
  }, [meta]);

  const setDrop = React.useCallback((next: DropTarget | null) => {
    dropTargetRef.current = next;
    setDropTarget(next);
  }, []);

  const clearDrag = React.useCallback(() => {
    dragItemRef.current = null;
    setDragItem(null);
    setDrop(null);
  }, [setDrop]);

  const activeMeta = optimisticMeta ?? meta;

  const slotColumns = React.useMemo(() => {
    const derived = columns
      .map((col) => {
        const slot = slotFromColumnKey(col.key);
        if (!slot) return null;
        return { slot, label: col.label.replace(/\n/g, " "), width: col.width };
      })
      .filter((item): item is { slot: string; label: string; width: number } => item !== null);
    if (derived.length > 0) return derived;
    return SLOT_KEYS.map((slot) => ({
      slot,
      label: slot === "NO" ? "Bez godziny" : slot,
      width: 240,
    }));
  }, [columns]);

  const placeCompany = React.useCallback(
    async (
      companyId: number,
      targetSlot: string | null,
      targetIndex: number | null,
      options?: { notifySuccess?: boolean }
    ) => {
      if (!activeMeta || busyRef.current) return;
      busyRef.current = true;
      setBusy(true);
      setOptimisticMeta(applyOptimisticMove(activeMeta, companyId, targetSlot, targetIndex));
      setOpenPickerSlot(null);
      try {
        const { data } = await apiClient.post<SheetTabPayload>(
          `/api/sheets/${sheetKey}/${tabKey}/matrix/`,
          {
            company_id: companyId,
            slot: targetSlot,
            target_index: targetIndex,
          }
        );
        if (onPayloadUpdated) {
          onPayloadUpdated(data);
        } else {
          onChanged();
        }
        setOptimisticMeta(null);
        if (options?.notifySuccess) {
          toast.success(
            targetSlot ? "Przypisano firmę do slotu." : "Cofnięto firmę do „Do ustawienia”."
          );
        }
      } catch (error: unknown) {
        setOptimisticMeta(null);
        const response = (
          error as {
            response?: { data?: { detail?: unknown; errors?: { detail?: unknown }[] } };
          }
        ).response;
        const detail =
          response?.data?.errors?.[0]?.detail ||
          response?.data?.detail ||
          "Nie udało się zapisać zmiany. Odśwież i spróbuj ponownie.";
        toast.error("Nie udało się zapisać zmiany.", { description: String(detail) });
        onChanged();
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [activeMeta, onChanged, onPayloadUpdated, sheetKey, tabKey]
  );

  const candidates = activeMeta?.candidates ?? [];
  const filteredCandidates = React.useMemo(
    () =>
      searchQuery.trim()
        ? candidates.filter((c) => matchesSearch(c, searchQuery))
        : candidates,
    [candidates, searchQuery]
  );

  if (columns.length === 0) {
    return <p className="p-4 text-sm text-muted-foreground">Brak kolumn harmonogramu.</p>;
  }

  const editable = Boolean(activeMeta?.editable);
  const commentColumn = activeMeta?.comment_column ?? null;
  const commentTabKey = activeMeta?.edit_tab ?? tabKey;
  const canCommit =
    getUserType() === "admin" || hasStaffRole("lg") || hasStaffRole("fr");
  const commentEditable = Boolean(commentColumn?.proposable);
  const placed = activeMeta?.placed_count ?? 0;
  const ownTotal = activeMeta?.own_build_total ?? 0;
  const hasSearch = searchQuery.trim().length > 0;

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
        <span>
          Firmy z własną zabudową: <strong className="font-medium text-foreground">{ownTotal}</strong>
          {" · "}
          Na tym dniu: <strong className="font-medium text-foreground">{placed}</strong>
          {ownTotal === 0
            ? " (brak zaznaczonej własnej zabudowy)"
            : placed === 0
              ? " (przypisz przyciskiem „+ przypisz”, przeciągnij z „Do ustawienia” albo ustaw na Głównym)"
              : null}
        </span>
        <span>
          {editable
            ? "Przeciągnij firmę między kolumnami, w kolumnie lub do „Do ustawienia”."
            : "Tylko podgląd - brak uprawnień do edycji."}
        </span>
      </div>

      <div className="flex min-h-0 flex-1 gap-2">
        <div className="h-full min-h-0 min-w-0 flex-1 overflow-x-auto overflow-y-hidden rounded-md border bg-background">
          <div className="grid h-full min-w-[780px] grid-cols-5 divide-x">
            {slotColumns.map(({ slot, label }) => {
              const items = activeMeta?.placements[slot] ?? [];
              const isSlotDrop =
                dropTarget?.kind === "slot" && dropTarget.slot === slot;
              const gapIndex = isSlotDrop ? dropTarget.gapIndex : -1;

              return (
                <div
                  key={slot}
                  className={cn(
                    "flex h-full min-h-0 flex-col transition-colors",
                    isSlotDrop && "bg-sky-500/5 ring-2 ring-inset ring-sky-500/50"
                  )}
                  onDragOver={(event) => {
                    if (!editable || busyRef.current || !dragItemRef.current) return;
                    event.preventDefault();
                    event.dataTransfer.dropEffect = "move";
                    if (
                      dropTargetRef.current?.kind !== "slot" ||
                      dropTargetRef.current.slot !== slot
                    ) {
                      setDrop({ kind: "slot", slot, gapIndex: items.length });
                    }
                  }}
                  onDragLeave={(event) => {
                    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                      if (
                        dropTargetRef.current?.kind === "slot" &&
                        dropTargetRef.current.slot === slot
                      ) {
                        setDrop(null);
                      }
                    }
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    const drag = dragItemRef.current;
                    const currentDrop = dropTargetRef.current;
                    clearDrag();
                    if (!editable || busyRef.current || !drag) return;
                    const resolvedGap =
                      currentDrop?.kind === "slot" && currentDrop.slot === slot
                        ? currentDrop.gapIndex
                        : items.length;
                    let insertIndex = resolvedGap;
                    if (drag.source === slot && drag.sourceIndex !== null) {
                      if (
                        resolvedGap === drag.sourceIndex ||
                        resolvedGap === drag.sourceIndex + 1
                      ) {
                        return;
                      }
                      insertIndex =
                        drag.sourceIndex < resolvedGap ? resolvedGap - 1 : resolvedGap;
                    }
                    void placeCompany(drag.companyId, slot, insertIndex);
                  }}
                >
                  <div className="flex shrink-0 items-center justify-between gap-2 border-b bg-background px-2.5 py-1.5">
                    <span className="truncate text-xs font-semibold">{label}</span>
                    <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                      {items.length}
                    </span>
                  </div>

                  <div
                    className="custom-scrollbar flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto p-1.5"
                    onDragOver={(event) => {
                      if (!editable || busyRef.current || !dragItemRef.current) return;
                      event.preventDefault();
                      event.dataTransfer.dropEffect = "move";
                      setDrop({ kind: "slot", slot, gapIndex: items.length });
                    }}
                  >
                    {items.length === 0 && !isSlotDrop && (
                      <div className="rounded border border-dashed px-2 py-2.5 text-center text-[11px] text-muted-foreground">
                        Brak firm
                      </div>
                    )}

                    {items.map((placement, index) => {
                      const isDragged = dragItem?.companyId === placement.company_id;
                      const matched = !hasSearch || matchesSearch(placement, searchQuery);
                      const subline = [placement.make, placement.registration]
                        .filter(Boolean)
                        .join(" - ");

                      return (
                        <React.Fragment key={placement.company_id}>
                          {isSlotDrop && gapIndex === index && <DropLine />}
                          <div
                            draggable={editable && !busy}
                            onDragStart={(event) => {
                              if (!editable || busyRef.current) {
                                event.preventDefault();
                                return;
                              }
                              const nextDrag: DragState = {
                                companyId: placement.company_id,
                                source: slot,
                                sourceIndex: index,
                              };
                              dragItemRef.current = nextDrag;
                              setDragItem(nextDrag);
                              event.dataTransfer.effectAllowed = "move";
                              event.dataTransfer.setData(
                                "text/plain",
                                String(placement.company_id)
                              );
                            }}
                            onDragEnd={clearDrag}
                            onDragOver={(event) => {
                              if (!editable || busyRef.current || !dragItemRef.current) return;
                              event.preventDefault();
                              event.stopPropagation();
                              event.dataTransfer.dropEffect = "move";
                              const rect = event.currentTarget.getBoundingClientRect();
                              const before = event.clientY < rect.top + rect.height / 2;
                              const nextGap = before ? index : index + 1;
                              if (
                                dropTargetRef.current?.kind !== "slot" ||
                                dropTargetRef.current.slot !== slot ||
                                dropTargetRef.current.gapIndex !== nextGap
                              ) {
                                setDrop({ kind: "slot", slot, gapIndex: nextGap });
                              }
                            }}
                            className={cn(
                              "group relative rounded-md border px-2 py-1 text-left text-xs text-slate-900 shadow-xs transition-opacity",
                              editable && "cursor-grab active:cursor-grabbing",
                              isDragged && "opacity-40",
                              hasSearch && !matched && "opacity-30",
                              hasSearch && matched && "ring-2 ring-sky-500"
                            )}
                            style={{
                              backgroundColor: placement.color,
                              colorScheme: "light",
                            }}
                          >
                            <div className="flex items-start gap-1.5 pr-6">
                              <span className="mt-0.5 shrink-0 text-[10px] font-semibold text-slate-600">
                                {index + 1}.
                              </span>
                              {editable && (
                                <GripVertical
                                  className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500/80"
                                  aria-hidden
                                />
                              )}
                              <div className="min-w-0 flex-1">
                                <div className="truncate font-semibold leading-tight">
                                  {placement.name}
                                </div>
                                {subline && (
                                  <div className="truncate text-[11px] leading-tight text-slate-700">
                                    {subline}
                                  </div>
                                )}
                              </div>
                            </div>

                            {editable && (
                              <button
                                type="button"
                                disabled={busy}
                                title="Cofnij do „Do ustawienia”"
                                onMouseDown={(event) => event.stopPropagation()}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  void placeCompany(placement.company_id, null, null, {
                                    notifySuccess: true,
                                  });
                                }}
                                className="absolute right-5 top-1 hidden rounded p-0.5 text-slate-600 hover:bg-black/10 hover:text-slate-900 group-hover:inline-flex"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            )}

                            <CommentCornerButton
                              count={
                                commentCounts[
                                  commentCountKey({
                                    kind: "company",
                                    companyId: placement.company_id,
                                    columnKey: MATRIX_COMMENT_COLUMN,
                                  })
                                ] ?? 0
                              }
                              onClick={() => {
                                setCommentTarget({
                                  kind: "company",
                                  companyId: placement.company_id,
                                  columnKey: MATRIX_COMMENT_COLUMN,
                                });
                                setCommentCurrentValue(placement.slot || null);
                                setCommentsOpen(true);
                              }}
                            />
                          </div>
                        </React.Fragment>
                      );
                    })}

                    {isSlotDrop && gapIndex >= items.length && <DropLine />}
                  </div>

                  {editable && (
                    <div className="shrink-0 border-t p-1.5">
                      <Popover
                        open={openPickerSlot === slot}
                        onOpenChange={(open) => setOpenPickerSlot(open ? slot : null)}
                      >
                        <PopoverTrigger asChild>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={busy}
                            className="h-7 w-full border-dashed text-xs text-muted-foreground hover:text-foreground"
                          >
                            <Plus className="mr-1 h-3.5 w-3.5" />
                            przypisz
                          </Button>
                        </PopoverTrigger>
                        <PopoverContent align="start" className="w-64 p-2">
                          {candidates.length === 0 ? (
                            <p className="text-xs text-muted-foreground">
                              Brak firm do przypisania. Na Głównym zaznacz własną zabudowę
                              albo zwolnij firmę z innego dnia/slotu.
                            </p>
                          ) : (
                            <div className="max-h-60 space-y-1 overflow-auto">
                              <p className="mb-1 text-xs font-medium text-muted-foreground">
                                Dodaj firmę do kolumny {label}:
                              </p>
                              {candidates.map((candidate) => (
                                <button
                                  key={candidate.company_id}
                                  type="button"
                                  disabled={busy}
                                  className="flex w-full items-start gap-2 rounded px-2 py-1 text-left text-xs hover:bg-muted"
                                  onClick={() =>
                                    void placeCompany(candidate.company_id, slot, null, {
                                      notifySuccess: true,
                                    })
                                  }
                                >
                                  <span
                                    className="mt-0.5 h-3 w-3 shrink-0 rounded-sm border"
                                    style={{ backgroundColor: candidate.color }}
                                    aria-hidden
                                  />
                                  <span className="min-w-0 flex-1">
                                    <span className="block font-medium">{candidate.name}</span>
                                    {(candidate.make || candidate.registration) && (
                                      <span className="block text-muted-foreground">
                                        {[candidate.make, candidate.registration]
                                          .filter(Boolean)
                                          .join(" - ")}
                                      </span>
                                    )}
                                    <span className="block text-muted-foreground">
                                      {REASON_LABEL[candidate.reason]}
                                    </span>
                                  </span>
                                </button>
                              ))}
                            </div>
                          )}
                        </PopoverContent>
                      </Popover>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {editable && (
          <aside
            className={cn(
              "custom-scrollbar w-64 shrink-0 overflow-y-auto rounded-md border bg-background p-2 text-xs transition-colors",
              dropTarget?.kind === "unassign" && "bg-sky-500/10 ring-2 ring-sky-500"
            )}
            onDragOver={(event) => {
              const drag = dragItemRef.current;
              if (!drag || drag.source === "candidates" || busyRef.current) return;
              event.preventDefault();
              event.dataTransfer.dropEffect = "move";
              if (dropTargetRef.current?.kind !== "unassign") {
                setDrop({ kind: "unassign" });
              }
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                if (dropTargetRef.current?.kind === "unassign") {
                  setDrop(null);
                }
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              const drag = dragItemRef.current;
              clearDrag();
              if (!drag || drag.source === "candidates" || busyRef.current) return;
              void placeCompany(drag.companyId, null, null, { notifySuccess: true });
            }}
          >
            <p className="mb-2 font-semibold">
              Do ustawienia ({filteredCandidates.length}
              {hasSearch && filteredCandidates.length !== candidates.length
                ? ` / ${candidates.length}`
                : ""}
              )
            </p>
            {dropTarget?.kind === "unassign" && (
              <div className="mb-2 rounded border border-dashed border-sky-500 bg-sky-500/10 px-2 py-2 text-center font-medium text-sky-600 dark:text-sky-400">
                Upuść tutaj, aby cofnąć do „Do ustawienia”
              </div>
            )}
            {filteredCandidates.length === 0 ? (
              <p className="text-muted-foreground">
                {candidates.length === 0
                  ? "Wszystkie firmy z zabudową mają ten dzień i slot albo nie ma takich firm."
                  : "Brak pasujących firm do wyszukiwania."}
              </p>
            ) : (
              <ul className="space-y-2">
                {filteredCandidates.map((candidate) => (
                  <li
                    key={candidate.company_id}
                    draggable={!busy}
                    onDragStart={(event) => {
                      if (busyRef.current) {
                        event.preventDefault();
                        return;
                      }
                      const nextDrag: DragState = {
                        companyId: candidate.company_id,
                        source: "candidates",
                        sourceIndex: null,
                      };
                      dragItemRef.current = nextDrag;
                      setDragItem(nextDrag);
                      event.dataTransfer.effectAllowed = "move";
                      event.dataTransfer.setData("text/plain", String(candidate.company_id));
                    }}
                    onDragEnd={clearDrag}
                    className={cn(
                      "rounded border px-2 py-1.5 transition-opacity",
                      !busy && "cursor-grab active:cursor-grabbing",
                      dragItem?.companyId === candidate.company_id && "opacity-40"
                    )}
                  >
                    <div className="flex items-start gap-1.5">
                      <GripVertical
                        className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground"
                        aria-hidden
                      />
                      <span
                        className="mt-1 h-3 w-3 shrink-0 rounded-sm border"
                        style={{ backgroundColor: candidate.color }}
                        aria-hidden
                      />
                      <div className="min-w-0 flex-1">
                        <div className="font-medium">{candidate.name}</div>
                        {(candidate.make || candidate.registration) && (
                          <div className="text-muted-foreground">
                            {[candidate.make, candidate.registration]
                              .filter(Boolean)
                              .join(" - ")}
                          </div>
                        )}
                        <div className="text-muted-foreground">
                          {REASON_LABEL[candidate.reason]}
                        </div>
                      </div>
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {SLOT_KEYS.filter((s) => s !== "NO").map((slot) => (
                        <button
                          key={slot}
                          type="button"
                          disabled={busy}
                          className="rounded border px-1 py-0.5 hover:bg-muted"
                          onClick={() =>
                            void placeCompany(candidate.company_id, slot, null, {
                              notifySuccess: true,
                            })
                          }
                        >
                          {slot}
                        </button>
                      ))}
                      <button
                        type="button"
                        disabled={busy}
                        className="rounded border px-1 py-0.5 hover:bg-muted"
                        onClick={() =>
                          void placeCompany(candidate.company_id, "NO", null, {
                            notifySuccess: true,
                          })
                        }
                      >
                        NO
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </aside>
        )}
      </div>

      <SheetCellCommentsDialog
        open={commentsOpen}
        onOpenChange={setCommentsOpen}
        target={commentTarget}
        sheetKey={sheetKey}
        tabKey={commentTabKey}
        title={commentTarget ? `Montaż · ${commentTarget.columnKey}` : "Montaż"}
        column={commentColumn}
        columnEditable={commentEditable}
        currentValue={commentCurrentValue}
        canCommit={canCommit}
        onChanged={onChanged}
      />
    </div>
  );
}
