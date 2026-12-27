"""Release check: opens the built Windows app and converts real files with it.

    python desktop/smoke_test.py path/to/doc4ai.exe

Needs requirements-desktop.txt, playwright (no browser download: it drives the
app's own window) and the app's window listening on port 9222, which
desktop-release.yml turns on in the registry. Not covered: the "save as" dialog.
"""
import base64
import io
import subprocess
import sys
import time
import zipfile

import requests
from PIL import Image, ImageDraw, ImageFont, ImageGrab

TEXT = 'HELLO WORLD'
DEBUG_PORT = 9222
WINDOW_TITLE = 'doc4ai — Document to Markdown Converter'  # same as launcher.py


def _docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
        ))
        z.writestr('_rels/.rels', (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="r1" Target="word/document.xml" Type="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships/officeDocument"/></Relationships>'
        ))
        z.writestr('word/document.xml', (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body><w:p><w:r><w:t>{TEXT}</w:t></w:r></w:p></w:body></w:document>'
        ))
    return buf.getvalue()


def _scan(fmt: str, **save_args) -> bytes:
    img = Image.new('RGB', (1000, 1400), 'white')
    ImageDraw.Draw(img).text((100, 200), TEXT, fill='black', font=ImageFont.load_default(90))
    if 'pages' in save_args:
        save_args = {'save_all': True, 'append_images': [img] * (save_args['pages'] - 1)}
    buf = io.BytesIO()
    img.save(buf, fmt, **save_args)
    return buf.getvalue()


def check(base: str) -> None:
    session = requests.Session()
    session.get(f'{base}/', timeout=30).raise_for_status()
    for name, data, partial in (
        ('text.docx', _docx(), False),
        ('scan.png', _scan('PNG'), False),
        ('scan.pdf', _scan('PDF', pages=6), True),  # only the first 5 pages are read
    ):
        response = session.post(
            f'{base}/convert/', files={'document': (name, data)},
            headers={'X-CSRFToken': session.cookies['csrftoken']}, timeout=120,
        )
        try:
            result = response.json()
        except ValueError:
            result = {}
        ok = TEXT in result.get('content', '').upper() and result.get('partial') is partial
        print(f'{"ok" if ok else "FAIL"}: {name} (HTTP {response.status_code})', flush=True)
        if not ok:
            sys.exit(f'{name}: {response.text[:500]}')


def _wait_for(what: str, probe, timeout: float = 90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if found := probe():
            print(f'ok: {what}', flush=True)
            return found
        time.sleep(1)
    sys.exit(f'FAIL: {what} not found after {timeout} s')


def _powershell(command: str) -> list[str]:
    return subprocess.run(
        ['powershell', '-NoProfile', '-Command', command], capture_output=True, text=True,
    ).stdout.split()


def _port() -> str | None:
    """The app picks a free port on each start, so ask Windows which one. The
    splash screen listens on a port of its own until it closes: wait for that
    instead of talking to it, which would confuse it."""
    ports = _powershell(
        'Get-NetTCPConnection -State Listen -OwningProcess (Get-Process doc4ai).Id'
        ' | Select-Object -ExpandProperty LocalPort'
    )
    return ports[0] if len(ports) == 1 else None


def _window() -> bool:
    import ctypes
    user32 = ctypes.windll.user32
    return bool(user32.IsWindowVisible(user32.FindWindowW(None, WINDOW_TITLE)))


def _browser() -> list[str]:
    return _powershell(
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -ne 'powershell.exe'"
        " -and $_.CommandLine -like '*/blob/main/PRIVACY-NOTICE*' }"
        ' | Select-Object -ExpandProperty Name'
    )


def check_privacy_popup() -> None:
    """The notice opens over the app and closes. Its links must open in the
    browser: inside the app window they would replace the app, with no way back."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        page = p.chromium.connect_over_cdp(f'http://127.0.0.1:{DEBUG_PORT}').contexts[0].pages[0]
        page.click('#privacyOpen')
        page.wait_for_selector('#privacyDialog h1')
        _save(Image.open(io.BytesIO(page.screenshot())), 'smoke-test-popup')
        page.click('#privacyDialog a[href*="PRIVACY-NOTICE"]')
        _wait_for('popup link opened in the browser', _browser, timeout=30)
        page.click('#privacyDialog form button')
        page.wait_for_selector('#privacyDialog', state='hidden')
        print('ok: privacy popup opens and closes', flush=True)


def _save(shot: Image.Image, name: str) -> None:
    shot.save(f'{name}.png')
    # Also in the log, for whoever can read it but not download artifacts.
    shot.thumbnail((900, 900))
    buf = io.BytesIO()
    shot.convert('RGB').save(buf, 'JPEG', quality=70)
    print(f'::group::{name} (base64 JPEG)')
    print(base64.encodebytes(buf.getvalue()).decode() + '::endgroup::', flush=True)


def main(exe: str) -> None:
    app = subprocess.Popen([exe])
    try:
        _wait_for('window', _window)
        port = _wait_for('server, with the splash screen closed', _port)
        check(f'http://127.0.0.1:{port}')
        check_privacy_popup()
        if app.poll() is not None:
            sys.exit(f'FAIL: the app closed by itself (code {app.returncode})')
    finally:
        _save(ImageGrab.grab(), 'smoke-test-screen')
        app.kill()


if __name__ == '__main__':
    main(sys.argv[1])
