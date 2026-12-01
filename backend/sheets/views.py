from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.permissions import HasStaffRole, IsAdmin

from . import comments as sheet_comments
from .definitions import CATALOG
from .definitions.common import user_display
from .edit_parts import edit_part_columns
from .mail_deadlines import deadlines_payload, update_deadlines
from .models import SheetCellChange, SheetCellComment, SheetCellDraft, SheetLayoutDefault
from .registry import ROW_STAFF
from .service import (
    SheetNotFoundError,
    SheetPermissionError,
    SheetValidationError,
    apply_cell_styles,
    apply_changes,
    build_sheet_media_zip,
    build_tab_payload,
    can_manage_custom_columns,
    company_queryset,
    create_custom_column,
    create_custom_group,
    create_staff_meal_guest,
    delete_custom_column,
    delete_custom_group,
    delete_custom_media,
    delete_staff_meal_guest,
    discard_drafts,
    parse_changes,
    place_matrix_company,
    present_history_value,
    restore_form_overrides,
    staff_cell_history,
    update_custom_column,
    upload_cell_file,
    upload_custom_media,
    visible_columns,
)
from .values import present, values_equal
from .xlsx import build_xlsx, build_xlsx_workbook


class HasAnyStaffRole(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.get_staff_roles())


def _resolve(user, sheet_key, tab_key):
    sheet = CATALOG.sheets.get(sheet_key)
    if sheet is None or not sheet.accessible_by(user):
        return None, None
    tab = sheet.tab(tab_key)
    if tab is None or tab not in sheet.tabs_for(user):
        return sheet, None
    return sheet, tab


class SheetCatalogView(APIView):
    """GET /api/sheets/ — sheets and tabs available to the current user."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request):
        user = request.user
        return Response([
            {
                'key': sheet.key,
                'title': sheet.title,
                'scoped': sheet.is_scoped_for(user),
                'tabs': [{'key': tab.key, 'title': tab.resolve_title()} for tab in sheet.tabs_for(user)],
            }
            for sheet in CATALOG.sheets_for(user)
        ])


class SheetCommentsView(APIView):
    """GET/POST /api/sheets/comments/ — thread for one cell."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request):
        try:
            items = sheet_comments.list_comments(
                request.user,
                company_id=request.query_params.get('company_id'),
                staff_user_id=request.query_params.get('staff_user_id'),
                column_key=request.query_params.get('column_key') or '',
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(items)

    def post(self, request):
        try:
            created = sheet_comments.create_comment(request.user, request.data if isinstance(request.data, dict) else {})
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(created, status=status.HTTP_201_CREATED)


class SheetCommentDetailView(APIView):
    """PATCH/DELETE /api/sheets/comments/<id>/."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def patch(self, request, comment_id: int):
        try:
            updated = sheet_comments.update_comment(
                request.user,
                comment_id,
                request.data if isinstance(request.data, dict) else {},
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(updated)

    def delete(self, request, comment_id: int):
        try:
            sheet_comments.delete_comment(request.user, comment_id)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SheetCommentApplyView(APIView):
    """POST /api/sheets/comments/<id>/apply/ — write proposed_value into the cell."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, comment_id: int):
        try:
            result = sheet_comments.apply_proposed_change(request.user, comment_id)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetStaffUsersView(APIView):
    """GET /api/sheets/staff-users/?q= — autocomplete for @mentions."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request):
        try:
            items = sheet_comments.search_staff_users(request.user, request.query_params.get('q') or '')
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(items)


class SheetNotificationsView(APIView):
    """GET /api/sheets/notifications/ — own mention notifications."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request):
        return Response(sheet_comments.list_notifications(request.user))


class SheetNotificationsReadView(APIView):
    """POST /api/sheets/notifications/read/ — mark as read."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        try:
            result = sheet_comments.mark_notifications_read(
                request.user,
                ids=data.get('ids'),
                all_unread=bool(data.get('all')),
            )
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


def _clean_tab_key_lists(raw, field_name: str) -> dict[str, list[str]] | None:
    """Validate {tab: [column keys]}; None means omit / leave unchanged."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f'{field_name} musi być obiektem')
    cleaned: dict[str, list[str]] = {}
    for tab_key, keys in raw.items():
        if not isinstance(tab_key, str) or not tab_key or len(tab_key) > 50:
            continue
        if not isinstance(keys, list):
            continue
        out: list[str] = []
        seen: set[str] = set()
        for key in keys:
            if not isinstance(key, str) or not key or len(key) > 100:
                continue
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
        cleaned[tab_key] = out
    return cleaned


def _clean_tab_group_maps(raw, field_name: str) -> dict[str, dict[str, str]] | None:
    """Validate {tab: {column_key: group_name}}; None means omit / leave unchanged."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f'{field_name} musi być obiektem')
    cleaned: dict[str, dict[str, str]] = {}
    for tab_key, mapping in raw.items():
        if not isinstance(tab_key, str) or not tab_key or len(tab_key) > 50:
            continue
        if not isinstance(mapping, dict):
            continue
        out: dict[str, str] = {}
        for col_key, group_name in mapping.items():
            if not isinstance(col_key, str) or not col_key or len(col_key) > 100:
                continue
            if not isinstance(group_name, str) or len(group_name) > 120:
                continue
            out[col_key] = group_name.strip()
        cleaned[tab_key] = out
    return cleaned


def _merge_tab_map(previous: dict, incoming: dict | None, merge_tab) -> dict:
    if incoming is None:
        return previous
    if isinstance(merge_tab, str) and merge_tab and merge_tab in incoming:
        return {**previous, merge_tab: incoming[merge_tab]}
    return incoming


class MailDeadlinesView(APIView):
    """
    GET  /api/sheets/mail-deadlines/ — dates for MAIL #1–#5 (any staff).
    PUT  /api/sheets/mail-deadlines/ — set them (admin, FR, LG).
    Body: {"dates": {"1": "2027-02-25", ... "5": "2027-03-09"}}
    """

    def get_permissions(self):
        if self.request.method == 'PUT':
            return [IsAuthenticated(), HasStaffRole('fr', 'lg')()]
        return [IsAuthenticated(), HasAnyStaffRole()]

    def get(self, request):
        return Response(deadlines_payload())

    def put(self, request):
        try:
            payload = update_deadlines(request.data)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload)


class SheetLayoutDefaultView(APIView):
    """
    GET  /api/sheets/<sheet>/layout/ — default widths, hidden columns and column order (any staff).
    PUT  /api/sheets/<sheet>/layout/ — publish that layout as default (admin only).
    Body PUT: {
      "column_widths": {"company.name": 180, ...},
      "hidden_by_tab": {"firmy": ["stand.day2", ...]},  # optional; merges per tab when merge_hidden_tab set
      "merge_hidden_tab": "firmy",  # optional: only replace that tab's hidden list
      "column_order_by_tab": {"firmy": ["stand.day2", ...]},  # optional; keys after the pinned first column
      "merge_order_tab": "firmy"  # optional: only replace that tab's order
    }
    """

    def get_permissions(self):
        if self.request.method == 'PUT':
            return [IsAuthenticated(), IsAdmin()]
        return [IsAuthenticated(), HasAnyStaffRole()]

    def get(self, request, sheet_key):
        sheet = CATALOG.sheets.get(sheet_key)
        if sheet is None or not sheet.accessible_by(request.user):
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        layout = SheetLayoutDefault.objects.filter(sheet_key=sheet_key).first()
        if layout is None:
            return Response({
                'column_widths': {},
                'hidden_by_tab': {},
                'column_order_by_tab': {},
                'column_groups_by_tab': {},
                'updated_at': None,
                'updated_by': None,
            })
        return Response({
            'column_widths': layout.column_widths or {},
            'hidden_by_tab': layout.hidden_by_tab or {},
            'column_order_by_tab': layout.column_order_by_tab or {},
            'column_groups_by_tab': layout.column_groups_by_tab or {},
            'updated_at': layout.updated_at.isoformat() if layout.updated_at else None,
            'updated_by': user_display(layout.updated_by) if layout.updated_by_id else None,
        })

    def put(self, request, sheet_key):
        sheet = CATALOG.sheets.get(sheet_key)
        if sheet is None or not sheet.accessible_by(request.user):
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        raw = request.data.get('column_widths')
        if not isinstance(raw, dict):
            return Response({'detail': 'Oczekiwano column_widths (obiekt).'}, status=status.HTTP_400_BAD_REQUEST)
        cleaned: dict[str, int] = {}
        for key, value in raw.items():
            if not isinstance(key, str) or not key or len(key) > 100:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            width = int(value)
            if 40 <= width <= 800:
                cleaned[key] = width
        try:
            hidden_incoming = _clean_tab_key_lists(request.data.get('hidden_by_tab'), 'hidden_by_tab')
            order_incoming = _clean_tab_key_lists(request.data.get('column_order_by_tab'), 'column_order_by_tab')
            groups_incoming = _clean_tab_group_maps(request.data.get('column_groups_by_tab'), 'column_groups_by_tab')
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        existing = SheetLayoutDefault.objects.filter(sheet_key=sheet_key).first()
        previous_hidden = (existing.hidden_by_tab or {}) if existing else {}
        previous_order = (existing.column_order_by_tab or {}) if existing else {}
        previous_groups = (existing.column_groups_by_tab or {}) if existing else {}
        hidden_final = _merge_tab_map(previous_hidden, hidden_incoming, request.data.get('merge_hidden_tab'))
        order_final = _merge_tab_map(previous_order, order_incoming, request.data.get('merge_order_tab'))
        groups_final = _merge_tab_map(previous_groups, groups_incoming, request.data.get('merge_groups_tab'))

        layout, _ = SheetLayoutDefault.objects.update_or_create(
            sheet_key=sheet_key,
            defaults={
                'column_widths': cleaned,
                'hidden_by_tab': hidden_final,
                'column_order_by_tab': order_final,
                'column_groups_by_tab': groups_final,
                'updated_by': request.user,
            },
        )
        return Response({
            'column_widths': layout.column_widths,
            'hidden_by_tab': layout.hidden_by_tab or {},
            'column_order_by_tab': layout.column_order_by_tab or {},
            'column_groups_by_tab': layout.column_groups_by_tab or {},
            'updated_at': layout.updated_at.isoformat(),
            'updated_by': user_display(request.user),
        })


class SheetCellStylesView(APIView):
    """PATCH .../styles/ — set fill colour on selected cells."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def patch(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        items = request.data.get('styles')
        if not isinstance(items, list) or not items:
            return Response({'detail': 'Oczekiwano {"styles": [...]}'}, status=status.HTTP_400_BAD_REQUEST)
        if len(items) > 2000:
            return Response({'detail': 'Za dużo stylów naraz.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = apply_cell_styles(sheet, tab, request.user, items)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetTabView(APIView):
    """GET /api/sheets/<sheet>/<tab>/ — columns + rows for one tab."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(build_tab_payload(sheet, tab, request.user))


class SheetCellsView(APIView):
    """
    PATCH /api/sheets/<sheet>/<tab>/cells/
    Body: {"changes": [{"company_id", "column_key", "value", "base", "mode"?}]}
    mode: edit (default) | draft | commit
    `base` = value the client saw before editing; a mismatch is reported as a conflict.
    """

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def patch(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = apply_changes(sheet, tab, request.user, parse_changes(request.data))
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        # Conflicts are per cell and the rest of the batch is applied, hence 200 + `conflicts` list.
        return Response(result)


class SheetCellsRestoreView(APIView):
    """POST .../cells/restore/ — restore form fields from SheetCellFormOverride.previous_value."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        cells = data.get('cells')
        try:
            result = restore_form_overrides(sheet, tab, request.user, cells)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetCellsDiscardView(APIView):
    """POST .../cells/discard/ — delete sheet drafts and leave the company form as it is."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            result = discard_drafts(sheet, tab, request.user, data.get('cells'))
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetCellsFileView(APIView):
    """
    POST .../cells/file/ — multipart upload for form graphics columns.
    Body: company_id, column_key, file?, mode=draft|commit, draft_path?
    """

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            company_id = int(request.data.get('company_id'))
        except (TypeError, ValueError):
            return Response(
                {'errors': [{'detail': 'Podaj company_id.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        column_key = request.data.get('column_key') or ''
        if not isinstance(column_key, str) or not column_key.strip():
            return Response(
                {'errors': [{'detail': 'Podaj column_key.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mode = request.data.get('mode') or 'commit'
        if not isinstance(mode, str):
            mode = 'commit'
        draft_path = request.data.get('draft_path') or ''
        if not isinstance(draft_path, str):
            draft_path = ''
        uploaded = request.FILES.get('file')
        try:
            result = upload_cell_file(
                sheet,
                tab,
                request.user,
                company_id,
                column_key.strip(),
                uploaded,
                mode=mode.strip(),
                draft_path=draft_path.strip(),
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetCellHistoryView(APIView):
    """GET .../history/?company_id=&column_key= — newest edits of one cell."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            company_id = int(request.query_params.get('company_id', ''))
        except (TypeError, ValueError):
            return Response({'detail': 'Podaj company_id.'}, status=status.HTTP_400_BAD_REQUEST)
        column_key = request.query_params.get('column_key') or ''
        column = next(
            (
                col
                for col in visible_columns(
                    tab,
                    request.user,
                    sheet_key=sheet.key,
                    include_hidden_custom=can_manage_custom_columns(request.user),
                )
                if col.key == column_key
            ),
            None,
        )
        if column is None:
            return Response({'detail': 'Nie znaleziono kolumny.'}, status=status.HTTP_404_NOT_FOUND)
        if tab.row_source == ROW_STAFF:
            history = staff_cell_history(sheet, tab, request.user, company_id, column_key)
            if history is None:
                return Response({'detail': 'Nie znaleziono osoby.'}, status=status.HTTP_404_NOT_FOUND)
            return Response(history)
        if not company_queryset(sheet, tab, request.user).filter(id=company_id).exists():
            return Response({'detail': 'Nie znaleziono firmy.'}, status=status.HTTP_404_NOT_FOUND)
        parts = edit_part_columns().get(column_key, ())
        part_by_key = {part.key: part for part in parts}
        change_keys = [column_key, *part_by_key.keys()] if parts else [column_key]
        changes = (
            SheetCellChange.objects.filter(company_id=company_id, column_key__in=change_keys)
            .select_related('changed_by')[:40]
        )
        entries: list[dict] = []
        for change in changes:
            part_col = part_by_key.get(change.column_key)
            col_def = part_col or column
            old_str = present_history_value(col_def, change.old_value)
            new_str = present_history_value(col_def, change.new_value)
            if part_col is not None:
                part_label = part_col.label.replace('\n', ' ').strip()
                old_str = f'{part_label}: {old_str or "—"}'
                new_str = f'{part_label}: {new_str or "—"}'
            entries.append({
                'old': old_str,
                'new': new_str,
                'by': user_display(change.changed_by),
                'at': change.changed_at.isoformat(),
                'kind': 'commit',
                'status': None,
                'note': '',
            })

        proposals = list(
            SheetCellComment.objects.filter(
                company_id=company_id,
                staff_user__isnull=True,
                staff_guest__isnull=True,
                column_key=column_key,
                proposed_value__isnull=False,
            )
            .select_related('author')
            .order_by('-updated_at', '-id')[:40]
        )
        for proposal in proposals:
            entries.append({
                'old': '',
                'new': present_history_value(column, proposal.proposed_value, parts),
                'by': user_display(proposal.author),
                'at': proposal.updated_at.isoformat(),
                'kind': 'proposal',
                'status': proposal.status,
                'note': proposal.body,
            })

        open_proposals = [p for p in proposals if p.status == SheetCellComment.STATUS_PROGRESS]
        if parts:
            drafts = list(
                SheetCellDraft.objects.filter(company_id=company_id, column_key__in=list(part_by_key.keys()))
                .select_related('updated_by')
            )
            if drafts:
                draft_dict = {d.column_key: d.value for d in drafts}
                matched = False
                for prop in open_proposals:
                    if not isinstance(prop.proposed_value, dict):
                        continue
                    if set(prop.proposed_value.keys()) == set(draft_dict.keys()):
                        ok = True
                        for pk, pval in draft_dict.items():
                            pcol = part_by_key.get(pk)
                            try:
                                if not (
                                    values_equal(pcol, prop.proposed_value.get(pk), pval)
                                    if pcol
                                    else prop.proposed_value.get(pk) == pval
                                ):
                                    ok = False
                                    break
                            except Exception:
                                if prop.proposed_value.get(pk) != pval:
                                    ok = False
                                    break
                        if ok:
                            matched = True
                            break
                if not matched:
                    latest_draft = max(drafts, key=lambda d: d.updated_at)
                    entries.append({
                        'old': '',
                        'new': present_history_value(column, draft_dict, parts),
                        'by': user_display(latest_draft.updated_by),
                        'at': latest_draft.updated_at.isoformat(),
                        'kind': 'draft',
                        'status': None,
                        'note': '',
                    })
        else:
            draft = (
                SheetCellDraft.objects.filter(company_id=company_id, column_key=column_key)
                .select_related('updated_by')
                .first()
            )
            if draft is not None:
                matched = False
                for prop in open_proposals:
                    try:
                        if values_equal(column, prop.proposed_value, draft.value):
                            matched = True
                            break
                    except Exception:
                        if prop.proposed_value == draft.value:
                            matched = True
                            break
                if not matched:
                    entries.append({
                        'old': '',
                        'new': present_history_value(column, draft.value),
                        'by': user_display(draft.updated_by),
                        'at': draft.updated_at.isoformat(),
                        'kind': 'draft',
                        'status': None,
                        'note': '',
                    })

        entries.sort(key=lambda entry: entry['at'], reverse=True)
        return Response(entries[:60])


def _xlsx_file_response(content: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(
        content,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
    return response


def _xlsx_response(
    matrix: list[list[str]],
    filename: str,
    *,
    fills: list[list[str | None]] | None = None,
    bold: list[list[bool]] | None = None,
    col_widths: list[float] | None = None,
    freeze_rows: int = 0,
    freeze_cols: int = 0,
) -> HttpResponse:
    return _xlsx_file_response(
        build_xlsx(
            matrix,
            fills=fills,
            bold=bold,
            col_widths=col_widths,
            freeze_rows=freeze_rows,
            freeze_cols=freeze_cols,
        ),
        filename,
    )


def _posted_sheet_entry(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    matrix = _posted_matrix(raw)
    if matrix is None:
        return None
    options = _posted_xlsx_options(raw, matrix)
    name = raw.get('name')
    if not isinstance(name, str) or not name.strip():
        name = 'Arkusz'
    return {
        'name': name.strip()[:80],
        'rows': matrix,
        **options,
    }


def _posted_matrix(payload) -> list[list[str]] | None:
    """Client sends the sheet as the user sees it (visible columns, active filters)."""
    if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
        return None
    rows = payload['rows']
    if not rows or len(rows) > 5000:
        return None
    matrix: list[list[str]] = []
    width = None
    for row in rows:
        if not isinstance(row, list) or not row or len(row) > 200:
            return None
        if width is None:
            width = len(row)
        if len(row) != width:
            return None
        matrix.append(['' if cell is None else str(cell)[:5000] for cell in row])
    return matrix


def _posted_style_grid(payload, key: str, width: int, height: int, cast):
    raw = payload.get(key)
    if not isinstance(raw, list) or len(raw) != height:
        return None
    out = []
    for row in raw:
        if not isinstance(row, list) or len(row) != width:
            return None
        out.append([cast(cell) for cell in row])
    return out


def _posted_xlsx_options(payload, matrix: list[list[str]]) -> dict:
    height = len(matrix)
    width = len(matrix[0]) if matrix else 0
    fills = _posted_style_grid(
        payload,
        'fills',
        width,
        height,
        lambda cell: cell if isinstance(cell, str) and cell else None,
    )
    bold = _posted_style_grid(
        payload,
        'bold',
        width,
        height,
        lambda cell: bool(cell),
    )
    col_widths = None
    raw_widths = payload.get('col_widths')
    if isinstance(raw_widths, list) and len(raw_widths) == width:
        cleaned: list[float] = []
        ok = True
        for value in raw_widths:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                ok = False
                break
            cleaned.append(float(value))
        if ok:
            col_widths = cleaned
    freeze_rows = payload.get('freeze_rows', 0)
    freeze_cols = payload.get('freeze_cols', 0)
    if not isinstance(freeze_rows, int) or isinstance(freeze_rows, bool):
        freeze_rows = 0
    if not isinstance(freeze_cols, int) or isinstance(freeze_cols, bool):
        freeze_cols = 0
    # Clamp to the posted matrix — LG Główny freezes 7 columns; a hard cap of 5 broke that.
    freeze_rows = max(0, min(height, freeze_rows))
    freeze_cols = max(0, min(width, freeze_cols))
    return {
        'fills': fills,
        'bold': bold,
        'col_widths': col_widths,
        'freeze_rows': freeze_rows,
        'freeze_cols': freeze_cols,
    }


class SheetXlsxView(APIView):
    """
    GET  .../xlsx/ — the whole tab the user is allowed to see.
    POST .../xlsx/ — the rows the browser sends (what is on screen: hidden columns
    and filtered-out firms stay out).
    """

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def get(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        payload = build_tab_payload(sheet, tab, request.user)
        columns = [col for col in payload['columns'] if not col.get('hidden_for_all')]
        defs = visible_columns(tab, request.user, sheet_key=sheet.key)
        matrix = [[col['label'] for col in columns]]
        for row in payload['rows']:
            matrix.append([present(col, row['cells'].get(col.key)) for col in defs])
        return _xlsx_response(matrix, f'{sheet_key}-{tab_key}')

    def post(self, request, sheet_key, tab_key):
        _sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)

        raw_sheets = request.data.get('sheets') if isinstance(request.data, dict) else None
        if isinstance(raw_sheets, list) and raw_sheets:
            if len(raw_sheets) > 40:
                return Response({'detail': 'Za dużo arkuszy naraz.'}, status=status.HTTP_400_BAD_REQUEST)
            parsed = []
            for item in raw_sheets:
                entry = _posted_sheet_entry(item)
                if entry is None:
                    return Response(
                        {'detail': 'Oczekiwano sheets[].rows jako macierz.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                parsed.append(entry)
            return _xlsx_file_response(build_xlsx_workbook(parsed), f'{sheet_key}-{tab_key}')

        matrix = _posted_matrix(request.data)
        if matrix is None:
            return Response(
                {'detail': 'Oczekiwano {"rows": [[...]]} albo {"sheets": [...]}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        options = _posted_xlsx_options(request.data, matrix)
        return _xlsx_response(matrix, f'{sheet_key}-{tab_key}', **options)


class SheetMediaZipView(APIView):
    """POST .../media/ — export selected (company_id, column_key) media cells as an organized ZIP."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        from datetime import datetime

        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)

        raw_cells = request.data.get('cells') if isinstance(request.data, dict) else None
        if not isinstance(raw_cells, list) or len(raw_cells) == 0:
            return Response(
                {'detail': 'Oczekiwano {"cells": [{"company_id": ..., "column_key": ...}]}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(raw_cells) > 20000:
            return Response(
                {'detail': 'Za dużo komórek naraz.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        zip_bytes, files_count, pdf_included, pdf_skipped = build_sheet_media_zip(
            sheet, request.user, raw_cells
        )
        if files_count == 0:
            response = HttpResponse(status=status.HTTP_204_NO_CONTENT)
            response['X-Export-Files-Count'] = '0'
            response['X-Export-Pdf-Included'] = '0'
            response['X-Export-Pdf-Skipped'] = str(pdf_skipped)
            return response

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'{sheet_key}_media_{timestamp}.zip'
        response = HttpResponse(zip_bytes, content_type='application/zip')
        response['Content-Disposition'] = (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
        )
        response['X-Export-Files-Count'] = str(files_count)
        response['X-Export-Pdf-Included'] = str(pdf_included)
        response['X-Export-Pdf-Skipped'] = str(pdf_skipped)
        return response


class SheetCustomColumnsView(APIView):
    """POST /api/sheets/<sheet>/<tab>/columns/ — create a custom column (admin / FR / LG)."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            created = create_custom_column(sheet, tab, request.user, data)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(created, status=status.HTTP_201_CREATED)


class SheetCustomColumnDetailView(APIView):
    """PATCH / DELETE /api/sheets/<sheet>/<tab>/columns/<col_key>/ — edit or delete a custom column."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def patch(self, request, sheet_key, tab_key, column_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            updated = update_custom_column(sheet, tab, request.user, column_key, data)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetNotFoundError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(updated)

    def delete(self, request, sheet_key, tab_key, column_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = delete_custom_column(sheet, tab, request.user, column_key)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetNotFoundError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetCustomGroupsView(APIView):
    """POST /api/sheets/<sheet>/<tab>/groups/ — create a custom column category."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            created = create_custom_group(sheet, tab, request.user, data)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(created, status=status.HTTP_201_CREATED)


class SheetCustomGroupDetailView(APIView):
    """DELETE /api/sheets/<sheet>/<tab>/groups/<group_id>/ — delete a custom column category."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def delete(self, request, sheet_key, tab_key, group_id):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = delete_custom_group(sheet, tab, request.user, group_id)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetNotFoundError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class SheetCustomMediaView(APIView):
    """POST / DELETE .../cells/media/ — upload or remove files in a custom file_link cell."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            company_id = int(request.data.get('company_id'))
        except (TypeError, ValueError):
            return Response(
                {'errors': [{'detail': 'Podaj company_id.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        column_key = request.data.get('column_key') or ''
        if not isinstance(column_key, str) or not column_key.strip():
            return Response(
                {'errors': [{'detail': 'Podaj column_key.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        files = request.FILES.getlist('files') or request.FILES.getlist('file')
        try:
            result = upload_custom_media(
                sheet,
                tab,
                request.user,
                company_id,
                column_key.strip(),
                files,
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)

    def delete(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        raw_company = data.get('company_id') if 'company_id' in data else request.query_params.get('company_id')
        try:
            company_id = int(raw_company)
        except (TypeError, ValueError):
            return Response(
                {'errors': [{'detail': 'Podaj company_id.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        column_key = data.get('column_key') or request.query_params.get('column_key') or ''
        if not isinstance(column_key, str) or not column_key.strip():
            return Response(
                {'errors': [{'detail': 'Podaj column_key.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        file_id = data.get('file_id') or request.query_params.get('file_id')
        raw_clear = data.get('clear_all') if 'clear_all' in data else request.query_params.get('clear_all')
        clear_all = str(raw_clear).lower() in ('1', 'true', 'yes') if raw_clear is not None else False
        try:
            result = delete_custom_media(
                sheet,
                tab,
                request.user,
                company_id,
                column_key.strip(),
                file_id=file_id if isinstance(file_id, str) else None,
                clear_all=clear_all,
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class StaffMealGuestCreateView(APIView):
    """POST .../guests/ — add a manual Beściak row without a user account."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        if tab.row_source != ROW_STAFF:
            return Response({'detail': 'Ta zakładka nie obsługuje ręcznych osób.'}, status=status.HTTP_400_BAD_REQUEST)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            created = create_staff_meal_guest(sheet, tab, request.user, data)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(created, status=status.HTTP_201_CREATED)


class StaffMealGuestDetailView(APIView):
    """DELETE .../guests/<guest_id>/ — remove a manual Beściak row."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def delete(self, request, sheet_key, tab_key, guest_id: int):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        if tab.row_source != ROW_STAFF:
            return Response({'detail': 'Ta zakładka nie obsługuje ręcznych osób.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            delete_staff_meal_guest(sheet, tab, request.user, guest_id)
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetNotFoundError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SheetMatrixPlaceView(APIView):
    """POST .../matrix/ — place, reorder, move, or unassign a firm in montage matrix."""

    permission_classes = [IsAuthenticated, HasAnyStaffRole]

    def post(self, request, sheet_key, tab_key):
        sheet, tab = _resolve(request.user, sheet_key, tab_key)
        if tab is None:
            return Response({'detail': 'Nie znaleziono arkusza.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        company_id = data.get('company_id')
        if not isinstance(company_id, int) or isinstance(company_id, bool):
            return Response(
                {'errors': [{'detail': 'Wymagane prawidłowe company_id.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        slot = data.get('slot')
        if slot is not None and not isinstance(slot, str):
            return Response(
                {'errors': [{'detail': 'Nieprawidłowy slot montażu.'}]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_index = data.get('target_index')
        try:
            payload = place_matrix_company(
                sheet,
                tab,
                request.user,
                company_id=company_id,
                slot=slot,
                target_index=target_index,
            )
        except SheetPermissionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except SheetValidationError as exc:
            return Response({'errors': exc.errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload)
