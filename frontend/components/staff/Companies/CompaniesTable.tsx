"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "@/lib/i18n";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  CompanyLanguageBadge,
  StatusBadges,
  TableRow as TableRowType,
} from "./StatusBadges";
import { formatDate, formatDateWithTime, formatFrRespName, formatRepresentativeName } from "./utils";
import {
  nativeCheckboxClassName,
  nativeChoiceAppearanceStyle,
} from "@/lib/native-choice-styles";

function formatPlannedStandDisplay(
  plannedSize: string | null | undefined,
  plannedDays: "day1" | "day2" | "both" | "" | null | undefined,
  plannedDaysCount: number | null | undefined,
  t: any
): string | null {
  const size = (plannedSize || "").trim();
  if (!size) return null;
  const sizeLabel = t(`companies.stand.sizes.${size}`) || size;
  let daysLabel = "";
  if (plannedDays === "day1") {
    daysLabel = "D1";
  } else if (plannedDays === "day2") {
    daysLabel = "D2";
  } else if (plannedDays === "both") {
    daysLabel = t("companies.invite.bothDays");
  } else if (plannedDaysCount === 1) {
    daysLabel = t("companies.invite.oneDay");
  } else if (plannedDaysCount === 2) {
    daysLabel = t("companies.invite.twoDays");
  }
  const prefix = t("companies.stand.plannedPrefix");
  return daysLabel
    ? `${prefix}: ${sizeLabel} (${daysLabel})`
    : `${prefix}: ${sizeLabel}`;
}

function formatStandDisplay(
  day1Stand: { stand_number: string; stand_size: string } | null,
  day2Stand: { stand_number: string; stand_size: string } | null,
  t: any
): string | null {
  const formatStandSize = (size: string): string => {
    return t(`companies.stand.sizes.${size}`) || size;
  };

  const stands: string[] = [];

  if (day1Stand?.stand_number) {
    stands.push(`D1: ${day1Stand.stand_number} (${formatStandSize(day1Stand.stand_size)})`);
  }

  if (day2Stand?.stand_number) {
    stands.push(`D2: ${day2Stand.stand_number} (${formatStandSize(day2Stand.stand_size)})`);
  }

  if (stands.length === 0) {
    return null;
  }

  return stands.join(", ");
}

export function rowSelectionKey(row: TableRowType): string {
  return `${row.type}-${row.data.id}`;
}

interface CompaniesTableProps {
  rows: TableRowType[];
  selectedKeys: Set<string>;
  onSelectionChange: (keys: Set<string>) => void;
  onInvitationClick?: (invitation: TableRowType & { type: "invitation" }) => void;
}

export function CompaniesTable({
  rows,
  selectedKeys,
  onSelectionChange,
  onInvitationClick,
}: CompaniesTableProps) {
  const { t, locale } = useTranslation();
  const router = useRouter();

  const allKeys = rows.map(rowSelectionKey);
  const allSelected = allKeys.length > 0 && allKeys.every((key) => selectedKeys.has(key));
  const someSelected = allKeys.some((key) => selectedKeys.has(key));

  const toggleRow = (key: string) => {
    const next = new Set(selectedKeys);
    if (next.has(key)) {
      next.delete(key);
    } else {
      next.add(key);
    }
    onSelectionChange(next);
  };

  const toggleAll = () => {
    if (allSelected) {
      onSelectionChange(new Set());
      return;
    }
    onSelectionChange(new Set(allKeys));
  };

  const getCreatedAtCell = (row: TableRowType) => {
    if (row.type === "company") {
      return formatDate(row.data.created_at, locale);
    } else {
      const expiresAt = new Date(row.data.expires_at);
      const now = new Date();
      const isExpired = expiresAt < now;

      return (
        <div className="flex items-center gap-4">
          <span>{formatDate(row.data.created_at, locale)}</span>
          <span
            className={`text-xs ${
              isExpired
                ? "text-red-600 dark:text-red-400"
                : "text-muted-foreground"
            }`}
          >
            {isExpired
              ? t("companies.invitations.expiredOn", {
                  date: formatDateWithTime(row.data.expires_at, locale),
                })
              : t("companies.invitations.expiresOn", {
                  date: formatDateWithTime(row.data.expires_at, locale),
                })}
          </span>
        </div>
      );
    }
  };

  const handleRowClick = (row: TableRowType) => {
    if (row.type === "company") {
      router.push(`/panel/staff/companies/${row.data.id}`);
    } else if (row.type === "invitation") {
      if (onInvitationClick) {
        onInvitationClick(row);
      } else {
        router.push(`/panel/staff/invitations/${row.data.id}`);
      }
    }
  };

  const checkboxClassName = nativeCheckboxClassName;

  return (
    <div className="rounded-md border overflow-hidden">
      <div className="overflow-x-auto">
        <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 px-2 sm:px-3">
                  <input
                    type="checkbox"
                    aria-label={t("reminders.selectAll")}
                    checked={allSelected}
                    ref={(el) => {
                      if (el) {
                        el.indeterminate = someSelected && !allSelected;
                      }
                    }}
                    onChange={toggleAll}
                    onClick={(e) => e.stopPropagation()}
                    className={checkboxClassName}
                    style={nativeChoiceAppearanceStyle}
                  />
                </TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{t("companies.table.name")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{t("companies.table.status")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden sm:table-cell">{t("companies.table.email")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden md:table-cell">{t("companies.table.representative")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden lg:table-cell">{t("companies.table.frResp")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{t("companies.table.standNumber")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{t("companies.table.completedStages")}</TableHead>
                <TableHead className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{t("companies.table.createdAt")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => {
                const key = rowSelectionKey(row);
                const isSelected = selectedKeys.has(key);
                const tableRow = (
                  <TableRow
                    key={key}
                    className="cursor-pointer hover:bg-muted/50"
                    onClick={() => handleRowClick(row)}
                  >
                    <TableCell
                      className="w-10 px-2 sm:px-3"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        aria-label={t("reminders.selectRow")}
                        checked={isSelected}
                        onChange={() => toggleRow(key)}
                        className={checkboxClassName}
                        style={nativeChoiceAppearanceStyle}
                      />
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5">
                        <span>
                          {row.type === "company"
                            ? row.data.name
                            : row.data.company_name}
                        </span>
                        <CompanyLanguageBadge language={row.data.language} />
                      </span>
                    </TableCell>
                    <TableCell className="px-2 sm:px-4 whitespace-nowrap">
                      <StatusBadges row={row} />
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden sm:table-cell">{row.data.email}</TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden md:table-cell">
                      {row.type === "company" ? (
                        formatRepresentativeName(
                          row.data.representative_name,
                          row.data.representative_surname
                        )
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap hidden lg:table-cell">
                      {row.type === "company"
                        ? formatFrRespName(
                            row.data.fr_resp_name,
                            row.data.fr_resp_surname,
                            row.data.fr_resp_email
                          )
                        : formatFrRespName(
                            row.data.fr_resp_name,
                            row.data.fr_resp_surname,
                            row.data.fr_resp_email
                          )}
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">
                      {row.type === "company" ? (() => {
                        const assigned = formatStandDisplay(
                          row.data.day1_stand,
                          row.data.day2_stand,
                          t
                        );
                        if (assigned) {
                          return <span className="text-xs sm:text-sm">{assigned}</span>;
                        }
                        const planned = formatPlannedStandDisplay(
                          row.data.planned_stand_size,
                          row.data.planned_days,
                          row.data.planned_days_count,
                          t
                        );
                        if (planned) {
                          return (
                            <span className="text-xs sm:text-sm italic text-muted-foreground">
                              {planned}
                            </span>
                          );
                        }
                        return (
                          <span className="text-xs sm:text-sm text-muted-foreground">
                            {t("companies.stand.notAssigned")}
                          </span>
                        );
                      })() : (() => {
                        const planned = formatPlannedStandDisplay(
                          row.data.planned_stand_size,
                          row.data.planned_days,
                          row.data.planned_days_count,
                          t
                        );
                        return planned ? (
                          <span className="text-xs sm:text-sm italic text-muted-foreground">
                            {planned}
                          </span>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        );
                      })()}
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">
                      {row.type === "company" ? (
                        <span>
                          {row.data.completed_stages_count}/5
                        </span>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-xs sm:text-sm px-2 sm:px-4 whitespace-nowrap">{getCreatedAtCell(row)}</TableCell>
                  </TableRow>
                );

              return tableRow;
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
