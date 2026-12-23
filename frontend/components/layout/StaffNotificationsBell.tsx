"use client";

import React from "react";
import Link from "next/link";
import useSWR from "swr";
import { Bell, ListOrdered, Mail, Megaphone, Plus, Sparkles } from "lucide-react";
import { apiClient, fetcher } from "@/lib/api";
import { getUserType, hasStaffRole } from "@/lib/auth";
import { useTranslation } from "@/lib/i18n";
import { latestUpdateOverview } from "@/content/updateOverview";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Button } from "@/components/ui/button";
import { CreateCompanyNotificationDialog } from "@/components/staff/CompanyNotifications/CreateCompanyNotificationDialog";
import { SentCompanyNotificationDetailDialog } from "@/components/staff/CompanyNotifications/SentCompanyNotificationDetailDialog";
import { AutoCompanyNotificationsDialog } from "@/components/staff/CompanyNotifications/AutoCompanyNotificationsDialog";
import {
  UpdateOverviewDialog,
  UPDATE_OVERVIEW_SYNC_EVENT,
  isUpdateOverviewActive,
  isUpdateOverviewBellUnread,
  markUpdateOverviewBellRead,
} from "@/components/staff/UpdateOverview/UpdateOverviewDialog";
import {
  COMPANY_NOTIFICATIONS_SWR_KEY,
  type AdminCompanyNotificationsResponse,
} from "@/lib/companyNotifications";
import type { SheetNotificationsResponse } from "@/lib/sheets/comments";
import { cn } from "@/lib/utils";

const POLL_MS = 30000;

export function StaffNotificationsBell({ accentColor }: { accentColor: string }) {
  const { t, locale } = useTranslation();
  const [popoverOpen, setPopoverOpen] = React.useState(false);
  const [activeTab, setActiveTab] = React.useState<"received" | "sent">("received");
  const [createDialogOpen, setCreateDialogOpen] = React.useState(false);
  const [autoQueueOpen, setAutoQueueOpen] = React.useState(false);
  const [selectedSentId, setSelectedSentId] = React.useState<number | null>(null);
  const [updateOverviewOpen, setUpdateOverviewOpen] = React.useState(false);
  const [showUpdateOverviewItem, setShowUpdateOverviewItem] = React.useState(false);
  const [updateOverviewUnread, setUpdateOverviewUnread] = React.useState(false);
  const [isAdmin, setIsAdmin] = React.useState(false);
  const [canSeeCompanyNotifs, setCanSeeCompanyNotifs] = React.useState(false);

  React.useEffect(() => {
    const admin = getUserType() === "admin";
    setIsAdmin(admin);
    setCanSeeCompanyNotifs(admin || hasStaffRole("fr") || hasStaffRole("opiekun"));
  }, []);

  React.useEffect(() => {
    const sync = () => {
      setShowUpdateOverviewItem(
        Boolean(latestUpdateOverview && isUpdateOverviewActive())
      );
      setUpdateOverviewUnread(isUpdateOverviewBellUnread());
    };
    sync();
    window.addEventListener(UPDATE_OVERVIEW_SYNC_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(UPDATE_OVERVIEW_SYNC_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  const { data, mutate } = useSWR<SheetNotificationsResponse>(
    "/api/sheets/notifications/",
    fetcher,
    { refreshInterval: POLL_MS }
  );

  const { data: companyNotifData, mutate: mutateCompanyNotifs } =
    useSWR<AdminCompanyNotificationsResponse>(
      canSeeCompanyNotifs ? COMPANY_NOTIFICATIONS_SWR_KEY : null,
      fetcher,
      { refreshInterval: POLL_MS }
    );

  const sheetUnread = data?.unread_count ?? 0;
  const companyStaffUnread = isAdmin ? 0 : companyNotifData?.staff_unread_count ?? 0;
  const updateOverviewUnreadCount = updateOverviewUnread ? 1 : 0;
  const unread = sheetUnread + companyStaffUnread + updateOverviewUnreadCount;

  const items = data?.items ?? [];
  const companyItems = companyNotifData?.items ?? [];
  const autoCount = React.useMemo(
    () => companyItems.filter((item) => item.include_future_companies).length,
    [companyItems]
  );

  const combinedStaffReceived = React.useMemo(() => {
    const sheetEntries = items.map((item) => ({
      kind: "sheet" as const,
      id: item.id,
      createdAt: item.created_at,
      item,
    }));
    const updateEntries =
      showUpdateOverviewItem && latestUpdateOverview
        ? [
            {
              kind: "update_overview" as const,
              id: latestUpdateOverview.releaseDate,
              createdAt: `${latestUpdateOverview.releaseDate}T00:00:00`,
              item: latestUpdateOverview,
            },
          ]
        : [];
    const baseEntries = isAdmin
      ? [...sheetEntries]
      : [
          ...sheetEntries,
          ...companyItems.map((item) => ({
            kind: "company" as const,
            id: item.id,
            createdAt: item.created_at,
            item,
          })),
        ];
    const sorted = [...baseEntries, ...updateEntries].sort((a, b) =>
      b.createdAt.localeCompare(a.createdAt)
    );
    if (updateOverviewUnread) {
      return [
        ...sorted.filter((e) => e.kind === "update_overview"),
        ...sorted.filter((e) => e.kind !== "update_overview"),
      ];
    }
    return sorted;
  }, [items, companyItems, isAdmin, showUpdateOverviewItem, updateOverviewUnread]);

  const markRead = async (ids?: number[]) => {
    try {
      if (ids) {
        await apiClient.post("/api/sheets/notifications/read/", { ids });
        await mutate();
        return;
      }
      if (updateOverviewUnread) {
        markUpdateOverviewBellRead();
      }
      const tasks: Array<Promise<unknown>> = [
        apiClient.post("/api/sheets/notifications/read/", { all: true }),
      ];
      if (!isAdmin && companyStaffUnread > 0) {
        tasks.push(
          apiClient.post(`${COMPANY_NOTIFICATIONS_SWR_KEY}staff-read/`, { all: true })
        );
      }
      await Promise.all(tasks);
      await Promise.all([mutate(), mutateCompanyNotifs()]);
    } catch {
      /* ignore background read failure */
    }
  };

  const markCompanyNotifRead = async (id: number) => {
    try {
      await apiClient.post(`${COMPANY_NOTIFICATIONS_SWR_KEY}staff-read/`, { ids: [id] });
      await mutateCompanyNotifs();
    } catch {
      /* ignore background read failure */
    }
  };

  return (
    <>
      <Popover open={popoverOpen} onOpenChange={setPopoverOpen}>
        <Tooltip>
          <TooltipTrigger asChild>
            <PopoverTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="relative h-9 w-9"
                aria-label={t("sheets.notifications.title")}
              >
                <Bell className="h-5 w-5" />
                {unread > 0 && (
                  <span
                    className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-semibold text-white"
                    style={{ backgroundColor: accentColor }}
                  >
                    {unread > 99 ? "99+" : unread}
                  </span>
                )}
              </Button>
            </PopoverTrigger>
          </TooltipTrigger>
          <TooltipContent side="bottom" className="max-w-xs">
            {t("sheets.notifications.tooltip")}
          </TooltipContent>
        </Tooltip>
        <PopoverContent align="end" className={cn("p-0", isAdmin ? "w-96" : "w-80")}>
          <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
            <p className="text-sm font-semibold">{t("sheets.notifications.title")}</p>
            <div className="flex items-center gap-2">
              {isAdmin && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 gap-1 px-2 text-xs"
                  onClick={() => {
                    setPopoverOpen(false);
                    setCreateDialogOpen(true);
                  }}
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>{t("staff.companyNotifications.newButton")}</span>
                </Button>
              )}
              {unread > 0 && !isAdmin && (
                <button
                  type="button"
                  className="text-xs text-muted-foreground hover:underline"
                  onClick={() => void markRead()}
                >
                  {t("sheets.notifications.markAll")}
                </button>
              )}
            </div>
          </div>

          {isAdmin && (
            <div className="grid grid-cols-2 border-b bg-muted/30 p-1 gap-1 text-xs">
              <button
                type="button"
                onClick={() => setActiveTab("received")}
                className={cn(
                  "rounded px-2 py-1.5 font-medium transition-colors flex items-center justify-center gap-1.5",
                  activeTab === "received"
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <span>{t("staff.companyNotifications.tabReceived")}</span>
                {unread > 0 && (
                  <span
                    className="inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-semibold text-white"
                    style={{ backgroundColor: accentColor }}
                  >
                    {unread > 99 ? "99+" : unread}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("sent")}
                className={cn(
                  "rounded px-2 py-1.5 font-medium transition-colors flex items-center justify-center gap-1.5",
                  activeTab === "sent"
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <span>{t("staff.companyNotifications.tabSent")}</span>
                {companyItems.length > 0 && (
                  <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-muted px-1 text-[10px] font-medium text-muted-foreground tabular-nums">
                    {companyItems.length}
                  </span>
                )}
              </button>
            </div>
          )}

          {!isAdmin || activeTab === "received" ? (
            <>
              {unread > 0 && isAdmin && (
                <div className="flex justify-end border-b px-3 py-1.5 bg-muted/20">
                  <button
                    type="button"
                    className="text-xs text-muted-foreground hover:underline"
                    onClick={() => void markRead()}
                  >
                    {t("sheets.notifications.markAll")}
                  </button>
                </div>
              )}
              <ul className="max-h-80 overflow-auto">
                {combinedStaffReceived.length === 0 && (
                  <li className="px-3 py-4 text-sm text-muted-foreground">
                    {t("sheets.notifications.empty")}
                  </li>
                )}
                {combinedStaffReceived.map((entry) => {
                  if (entry.kind === "update_overview") {
                    const uItem = entry.item;
                    return (
                      <li
                        key={`update-overview-${uItem.releaseDate}`}
                        className={cn(
                          "border-b last:border-0",
                          updateOverviewUnread && "bg-muted/40"
                        )}
                      >
                        <button
                          type="button"
                          className="block w-full px-3 py-2 text-left text-sm hover:bg-muted/60 transition-colors"
                          onClick={() => {
                            setPopoverOpen(false);
                            markUpdateOverviewBellRead();
                            setUpdateOverviewOpen(true);
                          }}
                        >
                          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                            <Sparkles
                              className="h-3.5 w-3.5 shrink-0"
                              style={{ color: accentColor }}
                            />
                            <span>{t("sheets.notifications.updateOverviewLabel")}</span>
                          </div>
                          <div className="font-medium text-foreground line-clamp-2">
                            {uItem.highlights[0] || t("sheets.notifications.updateOverviewLabel")}
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            {new Date(`${uItem.releaseDate}T00:00:00`).toLocaleDateString(
                              locale === "pl" ? "pl-PL" : "en-GB",
                              { day: "numeric", month: "long", year: "numeric" }
                            )}
                          </div>
                        </button>
                      </li>
                    );
                  }
                  if (entry.kind === "sheet") {
                    const item = entry.item;
                    return (
                      <li
                        key={`sheet-${item.id}`}
                        className={cn("border-b last:border-0", !item.read_at && "bg-muted/40")}
                      >
                        <Link
                          href={item.url}
                          className="block px-3 py-2 text-sm hover:bg-muted/60"
                          onClick={() => {
                            if (!item.read_at) void markRead([item.id]);
                            setPopoverOpen(false);
                          }}
                        >
                          <div className="text-xs text-muted-foreground">
                            {item.author?.label || t("sheets.someoneElse")}
                            {item.target_label ? ` · ${item.target_label}` : ""}
                          </div>
                          <div className="line-clamp-2">{item.body_preview}</div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            {new Date(item.created_at).toLocaleString(
                              locale === "pl" ? "pl-PL" : "en-GB"
                            )}
                          </div>
                        </Link>
                      </li>
                    );
                  }
                  const cItem = entry.item;
                  return (
                    <li
                      key={`company-${cItem.id}`}
                      className={cn("border-b last:border-0", !cItem.staff_read_at && "bg-muted/40")}
                    >
                      <button
                        type="button"
                        className="block w-full px-3 py-2 text-left text-sm hover:bg-muted/60 transition-colors"
                        onClick={() => {
                          setPopoverOpen(false);
                          if (!cItem.staff_read_at) {
                            void markCompanyNotifRead(cItem.id);
                          }
                          setSelectedSentId(cItem.id);
                        }}
                      >
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                          <Megaphone className="h-3.5 w-3.5 shrink-0" style={{ color: accentColor }} />
                          <span>
                            {t("staff.companyNotifications.staffAnnouncementLabel", {
                              count: cItem.recipients_count,
                            })}
                          </span>
                        </div>
                        <div className="font-medium text-foreground line-clamp-1">
                          {cItem.title}
                        </div>
                        <div className="mt-0.5 text-[11px] text-muted-foreground">
                          {t("staff.companyNotifications.dismissedStats", {
                            dismissed: cItem.dismissed_count,
                            total: cItem.recipients_count,
                          })}{" "}
                          ·{" "}
                          {new Date(cItem.created_at).toLocaleString(
                            locale === "pl" ? "pl-PL" : "en-GB"
                          )}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </>
          ) : (
            <>
              <div className="flex items-center justify-end border-b px-3 py-1.5 bg-muted/20">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-7 gap-1.5 px-2 text-xs"
                  onClick={() => {
                    setPopoverOpen(false);
                    setAutoQueueOpen(true);
                  }}
                >
                  <ListOrdered className="h-3.5 w-3.5" />
                  <span>
                    {t("staff.companyNotifications.autoQueueButton", {
                      count: autoCount,
                    })}
                  </span>
                </Button>
              </div>
              <ul className="max-h-80 overflow-auto">
                {companyItems.length === 0 && (
                  <li className="px-3 py-4 text-sm text-muted-foreground">
                    {t("staff.companyNotifications.sentEmpty")}
                  </li>
                )}
                {companyItems.map((item) => (
                  <li key={item.id} className="border-b last:border-0">
                    <button
                      type="button"
                      className="block w-full px-3 py-2.5 text-left text-sm hover:bg-muted/60 transition-colors"
                      onClick={() => {
                        setPopoverOpen(false);
                        setSelectedSentId(item.id);
                      }}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="font-medium text-foreground line-clamp-1">
                          {item.title}
                        </span>
                        <span
                          className={cn(
                            "shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium",
                            item.is_active
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-muted text-muted-foreground"
                          )}
                        >
                          {item.is_active
                            ? t("staff.companyNotifications.statusActive")
                            : t("staff.companyNotifications.statusHidden")}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
                        <span>
                          {t("staff.companyNotifications.dismissedStats", {
                            dismissed: item.dismissed_count,
                            total: item.recipients_count,
                          })}
                        </span>
                        {item.include_future_companies && (
                          <span className="rounded border px-1.5 py-0 text-[10px]">
                            {t("staff.companyNotifications.badgeAuto")}
                          </span>
                        )}
                        {item.send_email && (
                          <span className="inline-flex items-center gap-0.5 rounded border px-1.5 py-0 text-[10px]">
                            <Mail className="h-2.5 w-2.5" />
                            {t("staff.companyNotifications.badgeEmail")}
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-[11px] text-muted-foreground">
                        {new Date(item.created_at).toLocaleString(
                          locale === "pl" ? "pl-PL" : "en-GB"
                        )}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </PopoverContent>
      </Popover>

      {isAdmin && (
        <>
          <CreateCompanyNotificationDialog
            open={createDialogOpen}
            onOpenChange={setCreateDialogOpen}
            onOpenAutoQueue={() => setAutoQueueOpen(true)}
          />
          <AutoCompanyNotificationsDialog
            open={autoQueueOpen}
            onOpenChange={setAutoQueueOpen}
          />
        </>
      )}
      {canSeeCompanyNotifs && (
        <SentCompanyNotificationDetailDialog
          notificationId={selectedSentId}
          open={selectedSentId !== null}
          onOpenChange={(next) => {
            if (!next) setSelectedSentId(null);
          }}
          onOpenAutoQueue={isAdmin ? () => setAutoQueueOpen(true) : undefined}
        />
      )}
      <UpdateOverviewDialog
        open={updateOverviewOpen}
        onOpenChange={setUpdateOverviewOpen}
      />
    </>
  );
}
