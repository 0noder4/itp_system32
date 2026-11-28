"""Predictable, short company media naming helpers for Django FileFields and curated backups."""
from __future__ import annotations

import os
import re
import unicodedata
import uuid

_PL_TRANSLIT = str.maketrans({
    'ą': 'a', 'Ą': 'A',
    'ć': 'c', 'Ć': 'C',
    'ę': 'e', 'Ę': 'E',
    'ł': 'l', 'Ł': 'L',
    'ń': 'n', 'Ń': 'N',
    'ó': 'o', 'Ó': 'O',
    'ś': 's', 'Ś': 'S',
    'ź': 'z', 'Ź': 'Z',
    'ż': 'z', 'Ż': 'Z',
})

_NON_SLUG_RE = re.compile(r'[^a-z0-9]+')
_EXT_RE = re.compile(r'^\.[a-z0-9]{1,10}$')
_UNSAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WHITESPACE_RE = re.compile(r'\s+')


def slugify_company_name(name: str, max_len: int = 30) -> str:
    """Return an ASCII lowercase slug bounded to max_len (fallback: 'firma')."""
    text = (name or '').translate(_PL_TRANSLIT)
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    slug = _NON_SLUG_RE.sub('-', text.lower()).strip('-')
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip('-')
    return slug or 'firma'


def sanitize_readable_company_name(name: str, max_len: int = 30) -> str:
    """Return a readable filesystem-safe name preserving Polish letters and casing."""
    cleaned = _UNSAFE_FILENAME_RE.sub(' ', name or '')
    cleaned = _WHITESPACE_RE.sub(' ', cleaned).strip().strip('.')
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(' ._-')
    return cleaned or 'Firma'


def safe_extension(filename: str) -> str:
    """Return normalized lowercase extension (e.g. '.png') or empty string."""
    _base, ext = os.path.splitext(os.path.basename(filename or ''))
    ext = ext.lower().strip()
    return ext if _EXT_RE.match(ext) else ''


def build_company_media_upload_path(folder: str, company, filename: str) -> str:
    """Build `<folder>/<slug>_id<id>_<4hex><ext>` path for a company media upload."""
    company_id = getattr(company, 'id', None) or 0
    company_name = getattr(company, 'name', '') or ''
    slug = slugify_company_name(company_name, max_len=30)
    token = uuid.uuid4().hex[:4]
    ext = safe_extension(filename)
    clean_folder = folder.strip('/')
    return f'{clean_folder}/{slug}_id{company_id}_{token}{ext}'


def upload_logo_sign(instance, filename: str) -> str:
    return build_company_media_upload_path('logos', getattr(instance, 'company', None), filename)


def upload_fire_cert(instance, filename: str) -> str:
    return build_company_media_upload_path('fire_certs', getattr(instance, 'company', None), filename)


def upload_stand_visualization(instance, filename: str) -> str:
    return build_company_media_upload_path(
        'stand_visualizations', getattr(instance, 'company', None), filename
    )


def upload_catalogue_logo(instance, filename: str) -> str:
    return build_company_media_upload_path(
        'catalogue_logos', getattr(instance, 'company', None), filename
    )
