"use client";

import React from "react";
import useSWR, { mutate as globalMutate } from "swr";
import {
  ArrowDown,
  ArrowUp,
  Ban,
  Mail,
  MailX,
  Send,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { apiClient, fetcher } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import {
  COMPANY_NOTIFICATIONS_SWR_KEY,
  type AdminCompanyNotificationItem,
  type AdminCompanyNotificationsResponse,
  type CreateCompanyNotificationResponse,
} from "@/lib/companyNotifications";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

interface AutoCompanyNotificationsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function AutoCompanyNotificationsDialog({
  open,
  onOpenChange,
}: AutoCompanyNotificationsDialogProps) {
  const { t } = useTranslation();
  const [busyId, setBusyId] = React.useState<number | null>(null);
  const [isReordering, setIsReordering] = React.useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = React.useState<number | null>(
    null
  );
  const [confirmSendEmailId, setConfirmSendEmailId] = React.useState<number | null>(
    null
  );

  const { data, isLoading, mutate } =
    useSWR<AdminCompanyNotificationsResponse>(
      open ? COMPANY_NOTIFICATIONS_SWR_KEY : null,
      fetcher
    );

  React.useEffect(() => {
    if (!open) {
      setConfirmDeleteId(null);
      setConfirmSendEmailId(null);
      setBusyId(null);
      setIsReordering(false);
    }
  }, [open]);

  const autoItems = React.useMemo<AdminCompanyNotificationItem[]>(() => {
    if (!data?.items) return [];
    return data.items
      .filter((item) => item.include_future_companies)
      .sort((a, b) => {
        if (a.auto_send_order !== b.auto_send_order) {
          return a.auto_send_order - b.auto_send_order;
        }
        const byDate = a.created_at.localeCompare(b.created_at);
        if (byDate !== 0) return byDate;
        return a.id - b.id;
      });
  }, [data?.items]);

  const refreshAll = async () => {
    await Promise.all([mutate(), globalMutate(COMPANY_NOTIFICATIONS_SWR_KEY)]);
  };

  const handleMove = async (index: number, direction: -1 | 1) => {
    const targetIndex = index + direction;
    if (
      busyId !== null ||
      isReordering ||
      targetIndex < 0 ||
      targetIndex >= autoItems.length
    ) {
      return;
    }
    const nextOrder = [...autoItems];
    const [moved] = nextOrder.splice(index, 1);
    nextOrder.splice(targetIndex, 0, moved);

    setIsReordering(true);
    try {
      await apiClient.post(`${COMPANY_NOTIFICATIONS_SWR_KEY}auto-order/`, {
        ordered_ids: nextOrder.map((item) => item.id),
      });
      await refreshAll();
      toast.success(t("staff.companyNotifications.autoQueueOrderSaved"));
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setIsReordering(false);
    }
  };

  const handleToggleEmail = async (item: AdminCompanyNotificationItem) => {
    if (busyId !== null) return;
    const enabling = !item.send_email;
    const pendingCount = Math.max(0, item.recipients_count - item.email_sent_count);
    setBusyId(item.id);
    try {
      await apiClient.patch(`${COMPANY_NOTIFICATIONS_SWR_KEY}${item.id}/`, {
        send_email: enabling,
      });
      await refreshAll();
      if (enabling && item.is_active && pendingCount > 0) {
        toast.info(
          t("staff.companyNotifications.autoQueueEmailEnabledHint", {
            count: pendingCount,
          })
        );
      } else {
        toast.success(t("staff.companyNotifications.detailUpdated"));
      }
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setBusyId(null);
    }
  };

  const handleSendPendingEmails = async (item: AdminCompanyNotificationItem) => {
    if (busyId !== null || !item.is_active) return;
    const pendingCount = Math.max(0, item.recipients_count - item.email_sent_count);
    setBusyId(item.id);
    try {
      const resp = await apiClient.post<CreateCompanyNotificationResponse>(
        `${COMPANY_NOTIFICATIONS_SWR_KEY}${item.id}/send-pending-emails/`,
        {}
      );
      setConfirmSendEmailId(null);
      await refreshAll();
      const stats = resp.data.email_stats;
      if (stats && stats.sent === 0 && stats.failed === 0) {
        toast.info(t("staff.companyNotifications.sendPendingEmailsNone"));
      } else if (stats && stats.failed > 0) {
        toast.warning(
          t("staff.companyNotifications.sendPendingEmailsSuccessWithFailed", {
            sent: stats.sent,
            failed: stats.failed,
          })
        );
      } else {
        toast.success(
          t("staff.companyNotifications.sendPendingEmailsSuccess", {
            sent: stats?.sent ?? pendingCount,
          })
        );
      }
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setBusyId(null);
    }
  };

  const handleCancelFuture = async (item: AdminCompanyNotificationItem) => {
    if (busyId !== null) return;
    setBusyId(item.id);
    try {
      await apiClient.patch(`${COMPANY_NOTIFICATIONS_SWR_KEY}${item.id}/`, {
        include_future_companies: false,
      });
      await refreshAll();
      toast.success(t("staff.companyNotifications.autoQueueCancelled"));
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (id: number) => {
    if (busyId !== null) return;
    setBusyId(id);
    try {
      await apiClient.delete(`${COMPANY_NOTIFICATIONS_SWR_KEY}${id}/`);
      setConfirmDeleteId(null);
      await refreshAll();
      toast.success(t("staff.companyNotifications.autoQueueDeleted"));
    } catch {
      toast.error(t("staff.companyNotifications.detailError"));
    } finally {
      setBusyId(null);
    }
  };

  const scopeText = (item: AdminCompanyNotificationItem) => {
    if (item.target_mode === "all") {
      return t("staff.companyNotifications.detailScopeAll");
    }
    const statuses = item.target_statuses
      .map((code) => t(`companies.status.${code}`))
      .join(", ");
    return t("staff.companyNotifications.detailScopeStatuses", {
      statuses: statuses || "-",
    });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[760px] max-h-[85vh] flex flex-col gap-4 overflow-hidden">
        <DialogHeader className="shrink-0">
          <DialogTitle>
            {t("staff.companyNotifications.autoQueueTitle")}
          </DialogTitle>
          <DialogDescription>
            {t("staff.companyNotifications.autoQueueDescription")}
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-y-auto custom-scrollbar pr-1">
          {isLoading ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              {t("common.loading")}
            </p>
          ) : autoItems.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              {t("staff.companyNotifications.autoQueueEmpty")}
            </p>
          ) : (
            <ul className="space-y-2.5">
              {autoItems.map((item, index) => {
                const isBusy = busyId !== null || isReordering;
                return (
                  <li
                    key={item.id}
                    className="rounded-md border p-3.5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold tabular-nums text-foreground">
                        {index + 1}
                      </span>
                      <div className="min-w-0 space-y-1">
                        <p className="font-medium text-sm text-foreground truncate">
                          {item.title}
                        </p>
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="text-muted-foreground">
                            {scopeText(item)}
                          </span>
                          <span className="rounded-full border px-2 py-0.5 text-muted-foreground tabular-nums">
                            {item.lock_seconds} s
                          </span>
                          <span
                            className={cn(
                              "rounded-full px-2 py-0.5 font-medium",
                              item.is_active
                                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                                : "bg-muted text-muted-foreground"
                            )}
                          >
                            {item.is_active
                              ? t("staff.companyNotifications.statusActive")
                              : t("staff.companyNotifications.statusHidden")}
                          </span>
                          <span className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-muted-foreground tabular-nums">
                            <Mail className="h-3 w-3" />
                            {t("staff.companyNotifications.emailStats", {
                              sent: item.email_sent_count,
                              total: item.recipients_count,
                            })}
                          </span>
                          {item.send_email && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-blue-500/15 px-2 py-0.5 font-medium text-blue-700 dark:text-blue-300">
                              <Mail className="h-3 w-3" />
                              {t("staff.companyNotifications.badgeEmail")}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <Button
                        type="button"
                        variant="outline"
                        size="icon"
                        className="h-8 w-8"
                        disabled={isBusy || index === 0}
                        onClick={() => void handleMove(index, -1)}
                        aria-label={t("staff.companyNotifications.autoQueueMoveUp")}
                        title={t("staff.companyNotifications.autoQueueMoveUp")}
                      >
                        <ArrowUp className="h-4 w-4" />
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="icon"
                        className="h-8 w-8"
                        disabled={isBusy || index === autoItems.length - 1}
                        onClick={() => void handleMove(index, 1)}
                        aria-label={t("staff.companyNotifications.autoQueueMoveDown")}
                        title={t("staff.companyNotifications.autoQueueMoveDown")}
                      >
                        <ArrowDown className="h-4 w-4" />
                      </Button>
                      {item.is_active && item.recipients_count > item.email_sent_count && (
                        confirmSendEmailId === item.id ? (
                          <Button
                            type="button"
                            size="sm"
                            className="h-8 px-2 text-xs"
                            disabled={isBusy}
                            onClick={() => void handleSendPendingEmails(item)}
                          >
                            {t("staff.companyNotifications.sendPendingEmailsConfirm", {
                              count: item.recipients_count - item.email_sent_count,
                            })}
                          </Button>
                        ) : (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-8 gap-1 px-2 text-xs"
                            disabled={isBusy}
                            onClick={() => setConfirmSendEmailId(item.id)}
                          >
                            <Send className="h-3.5 w-3.5" />
                            <span>
                              {t("staff.companyNotifications.sendPendingEmailsShortButton", {
                                count: item.recipients_count - item.email_sent_count,
                              })}
                            </span>
                          </Button>
                        )
                      )}
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-8 gap-1 px-2 text-xs"
                        disabled={isBusy}
                        onClick={() => void handleToggleEmail(item)}
                      >
                        {item.send_email ? (
                          <>
                            <MailX className="h-3.5 w-3.5" />
                            <span>
                              {t("staff.companyNotifications.autoQueueDisableEmail")}
                            </span>
                          </>
                        ) : (
                          <>
                            <Mail className="h-3.5 w-3.5" />
                            <span>
                              {t("staff.companyNotifications.autoQueueEnableEmail")}
                            </span>
                          </>
                        )}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-8 gap-1 px-2 text-xs"
                        disabled={isBusy}
                        onClick={() => void handleCancelFuture(item)}
                      >
                        <Ban className="h-3.5 w-3.5" />
                        <span>
                          {t("staff.companyNotifications.autoQueueCancelFuture")}
                        </span>
                      </Button>
                      {confirmDeleteId === item.id ? (
                        <Button
                          type="button"
                          variant="destructive"
                          size="sm"
                          className="h-8 px-2 text-xs"
                          disabled={isBusy}
                          onClick={() => void handleDelete(item.id)}
                        >
                          {t("staff.companyNotifications.autoQueueDeleteConfirm")}
                        </Button>
                      ) : (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8 text-muted-foreground hover:text-destructive"
                          disabled={isBusy}
                          onClick={() => setConfirmDeleteId(item.id)}
                          aria-label={t("staff.companyNotifications.autoQueueDelete")}
                          title={t("staff.companyNotifications.autoQueueDelete")}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <DialogFooter className="shrink-0 border-t pt-3">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {t("exhibitor.notifications.closeButton")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
