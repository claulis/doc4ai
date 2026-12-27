import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import zipfile
from contextlib import contextmanager
from functools import lru_cache
from itertools import islice
from pathlib import Path

import markdown
from markdown.extensions.tables import TableExtension
from markdown.extensions.toc import TocExtension, slugify_unicode
from PIL import Image, ImageOps, UnidentifiedImageError

from converter import binary_locator
from django.conf import settings
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.safestring import mark_safe
from django.utils.translation import get_language, gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

# (code, native name) — native names so users recognize their own
# language regardless of which locale is currently active. The flag icon
# for each code is rendered as an inline SVG in the template (emoji flags
# don't render on Windows Chrome/Edge, which lacks color flag glyphs).
LANGUAGE_SWITCHER_OPTIONS = [
    ('en', 'English'),
    ('pt-br', 'Português'),
    ('it', 'Italiano'),
    ('de', 'Deutsch'),
    ('fr', 'Français'),
    ('es', 'Español'),
    ('zh-hans', '中文'),
    ('hi', 'हिन्दी'),
]

# GitHub's /releases/latest/download/<name> URL always redirects to that
# asset on whichever release is currently marked "latest" — so this link
# never needs updating when a new desktop build is published.
DESKTOP_DOWNLOAD_URL = 'https://github.com/claulis/doc4ai/releases/latest/download/doc4ai-setup.exe'
DESKTOP_RELEASE_URL = 'https://github.com/claulis/doc4ai/releases/latest'


@lru_cache
def _privacy_notice(filename):
    """The notice file as HTML, so the popup can't drift from the document."""
    html = markdown.markdown(
        (settings.BASE_DIR / filename).read_text(encoding='utf-8'),
        extensions=[TableExtension(), TocExtension(slugify=slugify_unicode)],
    )
    html = html.replace('href="./', 'href="https://github.com/claulis/doc4ai/blob/main/')
    # New tab: in the desktop app that means the browser. Without it the page
    # would replace the app, which has no back button.
    html = html.replace('href="https:', 'target="_blank" rel="noopener noreferrer" href="https:')
    return mark_safe(html)

ALLOWED_EXTENSIONS = {
    '.pdf', '.docx', '.pptx', '.xlsx', '.xls',
    '.html', '.htm', '.csv', '.json', '.xml', '.txt',
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.tif',
    '.epub', '.zip', '.msg',
}

# Extensions that are ZIP-based and must pass the zip-bomb check
_ZIP_LIKE = {'.zip', '.docx', '.xlsx', '.pptx', '.epub'}

# markitdown has no built-in OCR for plain images (without an LLM client it
# only reads EXIF metadata), so these always go through tesseract directly.
_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.tif'}

MAX_UPLOAD_SIZE = 50 * 1024 * 1024
_ZIPBOMB_MAX_UNCOMPRESSED = 512 * 1024 * 1024  # 512 MB

# Magic-byte signatures keyed by extension.
# Text-based formats (.html, .csv, .json, .xml, .txt) have no entry —
# they pass validation unconditionally.
_MAGIC: dict[str, bytes | tuple[bytes, ...]] = {
    '.pdf':  b'%PDF',
    '.png':  b'\x89PNG\r\n\x1a\n',
    '.jpg':  b'\xff\xd8\xff',
    '.jpeg': b'\xff\xd8\xff',
    '.gif':  (b'GIF87a', b'GIF89a'),
    '.bmp':  b'BM',
    '.tiff': (b'II*\x00', b'MM\x00*'),
    '.tif':  (b'II*\x00', b'MM\x00*'),
    # Office Open XML and plain ZIP share the PK header
    '.zip':  b'PK\x03\x04',
    '.docx': b'PK\x03\x04',
    '.xlsx': b'PK\x03\x04',
    '.pptx': b'PK\x03\x04',
    '.epub': b'PK\x03\x04',
    # Legacy OLE2 compound document
    '.xls':  b'\xd0\xcf\x11\xe0',
    '.msg':  b'\xd0\xcf\x11\xe0',
}


def _magic_ok(header: bytes, ext: str) -> bool:
    sig = _MAGIC.get(ext)
    if sig is None:
        return True
    if isinstance(sig, tuple):
        return any(header.startswith(s) for s in sig)
    return header.startswith(sig)


def _zip_safe(path: str) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            return sum(i.file_size for i in zf.infolist()) <= _ZIPBOMB_MAX_UNCOMPRESSED
    except zipfile.BadZipFile:
        return False


_PDFTOPPM = binary_locator.resolve_pdftoppm()
_TESSERACT = binary_locator.resolve_tesseract()
_TESSDATA_DIR = binary_locator.tessdata_dir()

# Tesseract's runtime (and memory use) grows with pixel count. The app runs
# on a resource-constrained instance (512 MB RAM, ~0.1 shared vCPU), so
# photos from phones/scanners — routinely 3000px+ on a side — need a much
# smaller working size than a beefier server would require. 1200px is still
# plenty for OCR of printed text (roughly 150 DPI on a normal page).
_OCR_MAX_DIMENSION = 1200

# Decoding costs ~5 bytes per pixel however small the file is: a 480 KB PNG
# can hold 169 megapixels and take over 1 GB. 40 MP peaks around 250 MB and
# still fits a 600 DPI A4 scan (35 MP).
_OCR_MAX_PIXELS = 40_000_000

# Overall wall-clock budget for OCR work on a multi-page PDF (rasterizing +
# every page's tesseract pass combined). The hosting platform's own reverse
# proxy drops the connection at ~60s no matter what timeout this app sets
# internally, so a document that can't finish in time needs to return
# whatever pages it did recognize rather than nothing at all.
_OCR_TIME_BUDGET = 40

# Hard cap on pages OCRed per PDF, independent of the time budget — this is
# a document converter for things like IDs and short forms, not a book
# scanner, and rendering every page of an oversized PDF at once is itself a
# memory spike on a 512 MB instance regardless of how much time is left.
_PDF_OCR_MAX_PAGES = 5

# Long side, in pixels, each PDF page is rendered at: A4 at 150 DPI. A fixed
# DPI would let the file pick the size — a 310-byte PDF declaring a 111-inch
# page took pdftoppm over 1 GB.
_PDF_RENDER_SIZE = 1754

# The server handles requests in threads, but 512 MB only fits one OCR and
# one MarkItDown conversion at a time. They wait separately, so a slow scan
# doesn't hold up someone converting a .docx.
# ponytail: per-process locks (as is the rate limit's cache), so this needs
# gunicorn --workers 1; use a shared store if it ever runs more than one.
_OCR_SLOT = threading.Lock()
_PARSE_SLOT = threading.Lock()

# Seconds to wait for a slot before telling the user to try again. Short
# because the OCR budget above still has to fit in the proxy's ~60s.
_SLOT_WAIT = 10

# Seconds a conversion may hold its slot. gunicorn's --timeout only sees the
# worker's main thread, so it can't notice one stuck in a conversion thread.
_SLOT_MAX = 90


class _Busy(Exception):
    pass


def _restart_worker() -> None:
    """Python can't kill a stuck thread, so end the process: gunicorn starts
    a new worker. Does nothing on the desktop, where that would close the app."""
    if not os.environ.get('SERVER_SOFTWARE', '').startswith('gunicorn'):
        return
    print(f'conversion stuck for {_SLOT_MAX}s, restarting worker', file=sys.stderr, flush=True)
    # The requests dying with this process can't run their own cleanup.
    shutil.rmtree(Path(settings.MEDIA_ROOT) / 'uploads', ignore_errors=True)
    os._exit(1)


@contextmanager
def _slot(lock):
    if not lock.acquire(timeout=_SLOT_WAIT):
        raise _Busy
    watchdog = threading.Timer(_SLOT_MAX, _restart_worker)
    watchdog.daemon = True
    watchdog.start()
    try:
        yield
    finally:
        watchdog.cancel()
        lock.release()


def client_ip(request) -> str:
    """Who the rate limit counts (settings.RATELIMIT_IP_META_KEY). On Render
    REMOTE_ADDR is the proxy, shared by every visitor. Cloudflare, in front of
    it, overwrites CF-Connecting-IP, whereas X-Forwarded-For keeps whatever
    the visitor sent. Elsewhere nothing vouches for the header: ignore it."""
    if os.environ.get('RENDER'):
        return request.META.get('HTTP_CF_CONNECTING_IP') or request.META['REMOTE_ADDR']
    return request.META['REMOTE_ADDR']


def _prepare_for_ocr(image_path: str, out_dir: str) -> str | None:
    """Preprocess an image for OCR: downscale if oversized, convert to
    grayscale, and boost contrast. This is standard OCR preprocessing that
    measurably helps tesseract on real-world photos (uneven lighting,
    low contrast) rather than clean flat scans. Returns the prepared file's
    path, or None if the image can't be read. Raises DecompressionBombError
    if it has too many pixels to decode safely."""
    try:
        with Image.open(image_path) as img:
            # Image.open only reads the header, so this runs before decoding.
            if img.width * img.height > _OCR_MAX_PIXELS:
                raise Image.DecompressionBombError(f'{img.width}x{img.height} image')
            # JPEG only (no-op otherwise): decode straight to a reduced size.
            img.draft('L', (2 * _OCR_MAX_DIMENSION, 2 * _OCR_MAX_DIMENSION))
            # Grayscale first: resizing 1 byte per pixel instead of 4.
            img = img.convert('L')
            img.thumbnail((_OCR_MAX_DIMENSION, _OCR_MAX_DIMENSION), Image.LANCZOS)
            img = ImageOps.autocontrast(img)
            out_path = os.path.join(out_dir, 'ocr-prepared.png')
            img.save(out_path, 'PNG')
            return out_path
    except (OSError, UnidentifiedImageError):
        return None


def _run_tesseract(ocr_path: str, psm: int | None = None, timeout: float = 40) -> tuple[str, bool]:
    """Returns (text, timed_out)."""
    cmd = [_TESSERACT, ocr_path, 'stdout', '-l', 'por+eng']
    if _TESSDATA_DIR:
        cmd += ['--tessdata-dir', _TESSDATA_DIR]
    if psm is not None:
        cmd += ['--psm', str(psm)]
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, encoding='utf-8', timeout=max(timeout, 1),
        )
        text = r.stdout.strip()
        if not text:
            print(
                f'tesseract (psm={psm}) produced no text (returncode={r.returncode}, '
                f'stderr={r.stderr[:500]!r})',
                file=sys.stderr,
            )
        return text, False
    except subprocess.TimeoutExpired as exc:
        print(f'tesseract (psm={psm}) timed out: {exc!r}', file=sys.stderr)
        return '', True
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f'tesseract (psm={psm}) failed: {exc!r}', file=sys.stderr)
        return '', False


def _tesseract_ocr(image_path: str, timeout: float = 40) -> tuple[str, bool]:
    """Run tesseract on a single image file. Returns (text, timed_out).

    Uses "sparse text" mode (PSM 11), which doesn't assume any particular
    page layout — it finds text wherever it is without expecting a single
    uniform block. That works about as well on a document-like scan as
    tesseract's default automatic segmentation, and unlike the default it
    also handles photos where text is scattered over a graphic layout (a
    flyer or poster). A single mode means a single tesseract invocation:
    on a resource-constrained instance, trying the default first and
    falling back to PSM 11 doubles worst-case latency past what the
    hosting platform's own request timeout allows.
    """
    if not os.path.exists(_TESSERACT):
        return '', False
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            ocr_path = _prepare_for_ocr(image_path, tmpdir)
        except Image.DecompressionBombError as exc:
            print(f'image refused: {exc}', file=sys.stderr)
            # Reported as a timeout because that message already tells the
            # user what to do: upload a lower-resolution scan.
            return '', True
        if ocr_path is None:
            return '', False
        return _run_tesseract(ocr_path, psm=11, timeout=timeout)


def _has_page(pdf_path: str, page_num: int) -> bool:
    from pdfminer.pdfpage import PDFPage  # comes with markitdown[pdf]
    with open(pdf_path, 'rb') as f:
        return any(True for _page in islice(PDFPage.get_pages(f), page_num - 1, None))


def _pdf_ocr(full_path: str) -> tuple[str, bool]:
    """OCR fallback for PDFs where text extraction returns empty (e.g. custom-encoded
    fonts, or a scanned/photographed document with no real text layer at all).

    Rasterizes and OCRs one page at a time (rather than rendering the whole
    document up front) so peak memory stays bounded to a single page on a
    512 MB instance, and runs within an overall time budget covering all of
    it combined. A document that can't finish in time returns whatever pages
    it did manage to recognize rather than failing the conversion outright —
    better a partial result than none, especially since the hosting
    platform's own proxy timeout can't be worked around from here.

    Returns (recognized_text, incomplete) — the second value lets the caller
    warn that pages are missing from the text or, if there is no text, tell
    "genuinely found nothing" apart from "didn't get to finish".
    """
    if not os.path.exists(_PDFTOPPM):
        return '', False
    deadline = time.monotonic() + _OCR_TIME_BUDGET
    texts = []
    ran_out_of_time = False
    with tempfile.TemporaryDirectory() as tmpdir:
        for page_num in range(1, _PDF_OCR_MAX_PAGES + 1):
            remaining = deadline - time.monotonic()
            if remaining < 5:
                ran_out_of_time = _has_page(full_path, page_num)
                break
            prefix = os.path.join(tmpdir, f'page{page_num}')
            try:
                subprocess.run(
                    [_PDFTOPPM, '-scale-to', str(_PDF_RENDER_SIZE), '-png',
                     '-f', str(page_num), '-l', str(page_num), full_path, prefix],
                    check=True, capture_output=True, timeout=min(remaining, 20),
                )
            except subprocess.TimeoutExpired:
                ran_out_of_time = True
                break
            except (subprocess.CalledProcessError, OSError):
                break  # rasterization failed — treat as no (more) pages

            page_prefix = f'page{page_num}'
            page_files = [
                f for f in os.listdir(tmpdir) if f.startswith(page_prefix) and f.endswith('.png')
            ]
            if not page_files:
                break  # page_num is past the end of the document

            page_path = os.path.join(tmpdir, page_files[0])
            remaining = deadline - time.monotonic()
            if remaining < 3:
                os.remove(page_path)
                ran_out_of_time = True
                break
            text, page_timed_out = _tesseract_ocr(page_path, timeout=remaining)
            os.remove(page_path)
            if text:
                texts.append(text)
            if page_timed_out:
                ran_out_of_time = True
                break
    over_limit = bool(texts) and _has_page(full_path, _PDF_OCR_MAX_PAGES + 1)
    return '\n\n'.join(texts), ran_out_of_time or over_limit


# Claude reads each page of a PDF as text plus an image of up to 1,568 tokens
# (platform.claude.com/docs/en/build-with-claude/pdf-support), and its chat app
# drops the images past 100 pages.
_PAGE_IMAGE_TOKENS = 1568
_PAGE_IMAGES_MAX_PAGES = 100


def _token_estimate(pdf_path: str, content: str, scanned: bool) -> dict | None:
    """Tokens the PDF and its .md would use in Claude, or None when there is no
    clear saving to show."""
    try:
        from pdfminer.pdfpage import PDFPage  # comes with markitdown[pdf]
        with open(pdf_path, 'rb') as f:
            pages = sum(1 for _page in islice(PDFPage.get_pages(f), _PAGE_IMAGES_MAX_PAGES + 1))
    except Exception:
        return None  # only an extra: never fail a conversion that worked
    if pages > _PAGE_IMAGES_MAX_PAGES:
        return None
    # ponytail: rule of thumb, only a real tokenizer beats it. Anthropic's glossary
    # gives 3.5 characters per token, and 30% more tokens on Claude 4.7 and later.
    # Bytes instead of characters, so Chinese and Hindi aren't underestimated.
    md = math.ceil(len(content.encode()) / 2.7)
    pdf = pages * _PAGE_IMAGE_TOKENS + (0 if scanned else md)
    # Under 10% is within the error of the estimate.
    return {'pdf': pdf, 'md': md} if md <= 0.9 * pdf else None


def _safe_stem(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r'[^\w\-. ]', '_', stem)
    return stem[:100] or 'documento'


@ensure_csrf_cookie
def index(request):
    js_strings = {
        'tooLarge': _('File too large. The maximum allowed size is 50 MB.'),
        'lessThan5s': _('less than 5 s'),
        'secondsFormat': _('~%s s'),
        'minutesFormat': _('~%s min'),
        'uploading': _('Uploading...'),
        'uploadingPct': _('Uploading... %s%'),
        'converting': _('Converting · %s'),
        'finalizing': _('Finalizing...'),
        'errorGeneric': _('Could not convert the file. Try again with another document.'),
        'errorNoFile': _('No file was selected.'),
        'errorTooLarge': _('File too large. The maximum allowed size is 50 MB.'),
        'errorUnsupportedType': _("This file type isn't supported."),
        'errorCorrupted': _('The file appears to be corrupted or invalid.'),
        'errorConversionFailed': _('Something went wrong while converting this file.'),
        'errorNoContent': _('No readable text could be found in this file.'),
        'errorOcrTimeout': _(
            'This document took too long to process (it may have several pages or '
            'large scanned images). Try uploading fewer pages at a time, or a '
            'lower-resolution scan.'
        ),
        'tokensSaved': _('About {percent}% fewer tokens in Claude'),
        'tokensDetail': _(
            'Estimate: the PDF would use about {pdf} tokens; the .md, about {md}. '
            'Charts and images are not in the .md.'
        ),
        'errorBusy': _('Too many conversions right now. Wait a minute and try again.'),
    }
    notice_language = 'pt-BR' if get_language() == 'pt-br' else 'en'
    return render(request, 'converter/index.html', {
        'notice_language': notice_language,
        'privacy_notice': _privacy_notice(
            'PRIVACY-NOTICE.pt-BR.md' if notice_language == 'pt-BR' else 'PRIVACY-NOTICE.md'
        ),
        'language_options': LANGUAGE_SWITCHER_OPTIONS,
        'js_strings': js_strings,
        'desktop_download_url': DESKTOP_DOWNLOAD_URL,
        'desktop_release_url': DESKTOP_RELEASE_URL,
        'is_desktop_app': settings.DESKTOP_MODE,
    })


@ratelimit(key='ip', rate='10/m', method='POST', block=False)
@require_POST
def convert(request):
    if request.limited:
        return JsonResponse({'success': False, 'error': 'busy'}, status=429)

    file = request.FILES.get('document')
    if not file:
        return JsonResponse({'success': False, 'error': 'no_file'}, status=400)

    if file.size > MAX_UPLOAD_SIZE:
        return JsonResponse({'success': False, 'error': 'too_large'}, status=400)

    ext = os.path.splitext(file.name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return JsonResponse({'success': False, 'error': 'unsupported_type'}, status=400)

    header = file.read(16)
    file.seek(0)
    if not _magic_ok(header, ext):
        return JsonResponse({'success': False, 'error': 'corrupted'}, status=400)

    file_id = str(uuid.uuid4())
    temp_name = f'{file_id}{ext}'
    temp_path = default_storage.save(f'uploads/{temp_name}', file)
    full_path = str(Path(settings.MEDIA_ROOT) / temp_path)

    incomplete = False
    tokens = None
    try:
        if ext in _ZIP_LIKE and not _zip_safe(full_path):
            return JsonResponse({'success': False, 'error': 'corrupted'}, status=400)

        if ext in _IMAGE_EXTENSIONS:
            # markitdown has no real OCR for plain images (just EXIF
            # metadata without an LLM client), so skip it entirely rather
            # than pay for importing its heavy dependencies (pandas, numpy,
            # onnxruntime) on top of running tesseract — this app runs on a
            # memory-constrained instance where that stacks up fast.
            with _slot(_OCR_SLOT):
                content, incomplete = _tesseract_ocr(full_path)
        else:
            with _slot(_PARSE_SLOT):
                from markitdown import MarkItDown, StreamInfo
                # local_path is only a label here: the text of a .zip quotes
                # it, and the real one would show the server's folders.
                result = MarkItDown().convert_local(
                    full_path, stream_info=StreamInfo(local_path=file.name),
                )
                content = result.text_content
            if ext == '.pdf':
                scanned = not content.strip()
                if scanned:
                    with _slot(_OCR_SLOT):
                        content, incomplete = _pdf_ocr(full_path)
                if not incomplete:  # missing pages would count as savings
                    tokens = _token_estimate(full_path, content, scanned)
    except _Busy:
        return JsonResponse({'success': False, 'error': 'busy'}, status=503)
    except Exception:
        print(f'conversion failed for {ext}: {traceback.format_exc()}', file=sys.stderr)
        return JsonResponse({'success': False, 'error': 'conversion_failed'}, status=500)
    finally:
        if os.path.exists(full_path):
            os.remove(full_path)

    if not content or not content.strip():
        if incomplete:
            return JsonResponse({'success': False, 'error': 'ocr_timeout'}, status=422)
        return JsonResponse({'success': False, 'error': 'no_content'}, status=422)

    out_name = f'{_safe_stem(file.name)}.md'
    return JsonResponse({
        'success': True,
        'content': content,
        'filename': out_name,
        'partial': incomplete,
        'tokens': tokens,
    })
