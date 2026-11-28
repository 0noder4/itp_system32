"""Curated active-only media mirror for Google Drive backup (readable company names)."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil

from django.conf import settings

from companies.media_naming import (
    safe_extension,
    sanitize_readable_company_name,
    slugify_company_name,
)
from companies.models import Company, Description, Settings, StandDetails
from sheets.models import SheetCellValue

logger = logging.getLogger(__name__)


def _resolve_media_path(storage_name: str) -> Path | None:
    if not storage_name or not getattr(settings, 'MEDIA_ROOT', None):
        return None
    media_root = Path(settings.MEDIA_ROOT).resolve()
    candidate = (media_root / storage_name.lstrip('/\\')).resolve()
    try:
        candidate.relative_to(media_root)
    except ValueError:
        logger.warning('Skipping curated media outside MEDIA_ROOT: %r', storage_name)
        return None
    if not candidate.is_file():
        logger.warning('Skipping missing media file for curated mirror: %s', storage_name)
        return None
    return candidate


def _stand_tag_for_company(company: Company) -> str:
    stands = {s.day: (s.stand_number or '').strip() for s in company.stand_all.all()}
    d1 = stands.get('day1', '')
    d2 = stands.get('day2', '')
    if d1 in ('', 'brak'):
        d1 = ''
    if d2 in ('', 'brak'):
        d2 = ''
    if d1 and d2:
        return f' [{d1}]' if d1 == d2 else f' [{d1}-{d2}]'
    if d1:
        return f' [D1-{d1}]'
    if d2:
        return f' [D2-{d2}]'
    return ''


def _curated_company_filename(company: Company, storage_name: str) -> str:
    readable = sanitize_readable_company_name(company.name, max_len=30)
    stand_tag = _stand_tag_for_company(company)
    ext = safe_extension(storage_name)
    return f'{readable}{stand_tag}_id{company.id}{ext}'


def _unique_rel_path(used: set[Path], rel_path: Path) -> Path:
    if rel_path not in used:
        used.add(rel_path)
        return rel_path
    stem = rel_path.stem
    suffix = rel_path.suffix
    counter = 2
    while True:
        candidate = rel_path.with_name(f'{stem}_{counter}{suffix}')
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1


def _collect_active_media_map() -> dict[Path, Path]:
    """Return mapping of {relative_target_path: absolute_source_path} for active DB media."""
    targets: dict[Path, Path] = {}
    used: set[Path] = set()

    stand_qs = (
        StandDetails.objects.select_related('company')
        .prefetch_related('company__stand_all')
        .order_by('company_id')
    )
    stand_fields = (
        ('logo_sign_file', 'logos'),
        ('fire_cert', 'fire_certs'),
        ('stand_visualization', 'stand_visualizations'),
    )
    for details in stand_qs:
        for field_name, folder in stand_fields:
            field_val = getattr(details, field_name, None)
            storage_name = getattr(field_val, 'name', '') if field_val else ''
            src = _resolve_media_path(storage_name)
            if src is None:
                continue
            rel = _unique_rel_path(
                used,
                Path(folder) / _curated_company_filename(details.company, storage_name),
            )
            targets[rel] = src

    desc_qs = (
        Description.objects.exclude(logo_file='')
        .filter(logo_file__isnull=False)
        .select_related('company')
        .prefetch_related('company__stand_all')
        .order_by('company_id')
    )
    for desc in desc_qs:
        storage_name = getattr(desc.logo_file, 'name', '') if desc.logo_file else ''
        src = _resolve_media_path(storage_name)
        if src is None:
            continue
        rel = _unique_rel_path(
            used,
            Path('catalogue_logos') / _curated_company_filename(desc.company, storage_name),
        )
        targets[rel] = src

    settings_obj = Settings.get_settings()
    for field_name, folder in (('terms_pdf', 'terms'), ('carpet_catalog_image', 'carpet_catalog')):
        field_val = getattr(settings_obj, field_name, None)
        storage_name = getattr(field_val, 'name', '') if field_val else ''
        src = _resolve_media_path(storage_name)
        if src is not None:
            rel = _unique_rel_path(used, Path(folder) / os.path.basename(storage_name))
            targets[rel] = src

    cell_qs = SheetCellValue.objects.select_related('company').order_by('company_id', 'column_key')
    for cell in cell_qs:
        if not isinstance(cell.value, list):
            continue
        comp_slug = slugify_company_name(cell.company.name, max_len=24)
        col_slug = slugify_company_name(cell.column_key, max_len=24)
        for idx, item in enumerate(cell.value, start=1):
            if not isinstance(item, dict):
                continue
            storage_name = item.get('path') or ''
            if not isinstance(storage_name, str) or not storage_name.startswith('sheet_custom_media/'):
                continue
            src = _resolve_media_path(storage_name)
            if src is None:
                continue
            ext = safe_extension(item.get('name') or storage_name)
            filename = f'{comp_slug}_id{cell.company_id}_{col_slug}_{idx}{ext}'
            rel = _unique_rel_path(used, Path('sheet_custom_media') / filename)
            targets[rel] = src

    return targets


def _needs_copy(src: Path, dst: Path) -> bool:
    if not dst.is_file():
        return True
    src_stat = src.stat()
    dst_stat = dst.stat()
    return src_stat.st_size != dst_stat.st_size or int(src_stat.st_mtime) != int(dst_stat.st_mtime)


def sync_curated_media_dir(curated_dir: str | Path) -> dict[str, int]:
    """Incrementally mirror active DB-referenced media files into curated_dir."""
    root = Path(curated_dir)
    root.mkdir(parents=True, exist_ok=True)

    targets = _collect_active_media_map()
    copied = 0
    for rel_path, src in targets.items():
        dst = root / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        if _needs_copy(src, dst):
            shutil.copy2(src, dst)
            copied += 1

    expected_abs = {root / rel_path for rel_path in targets}
    removed = 0
    for existing in sorted(root.rglob('*'), reverse=True):
        if existing.is_file() or existing.is_symlink():
            if existing not in expected_abs:
                existing.unlink()
                removed += 1
        elif existing.is_dir():
            try:
                existing.rmdir()
            except OSError:
                pass

    return {'total': len(targets), 'copied': copied, 'removed': removed}
