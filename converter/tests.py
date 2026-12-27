import importlib.util
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import zipfile
from unittest import mock, skipUnless

from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image

from converter import token_estimate, views


class UnsupportedFormatTests(SimpleTestCase):
    def setUp(self):
        cache.clear()  # the rate limit is counted per IP in the cache

    def _error_for(self, name, content):
        response = self.client.post('/convert/', {'document': SimpleUploadedFile(name, content)})
        return response.status_code, response.json().get('error')

    def test_audio_is_rejected(self):
        for name, content in [('a.wav', b'RIFF0000WAVE'), ('a.mp3', b'ID3')]:
            with self.subTest(name):
                self.assertEqual(self._error_for(name, content), (400, 'unsupported_type'))

    def test_legacy_word_and_powerpoint_are_rejected(self):
        for name in ('a.doc', 'a.ppt'):
            with self.subTest(name):
                self.assertEqual(
                    self._error_for(name, b'\xd0\xcf\x11\xe0' + b'\0' * 512),
                    (400, 'unsupported_type'),
                )

    def test_speech_recognition_is_not_installed(self):
        # markitdown sends audio to Google whenever this package is present,
        # including audio found inside a .zip — which the extension check
        # above can't see. Its absence is what keeps conversions local.
        self.assertIsNone(
            importlib.util.find_spec('speech_recognition'),
            'reinstall from requirements.txt in a clean environment',
        )


class RateLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def _statuses(self, count, **headers):
        return [self.client.post('/convert/', **headers).status_code for _ in range(count)]

    @mock.patch.dict(os.environ, {'RENDER': 'true'})
    def test_each_visitor_behind_render_has_their_own_limit(self):
        self._statuses(10, HTTP_CF_CONNECTING_IP='203.0.113.1')
        self.assertEqual(self._statuses(1, HTTP_CF_CONNECTING_IP='203.0.113.1'), [429])
        self.assertEqual(self._statuses(1, HTTP_CF_CONNECTING_IP='203.0.113.2'), [400])

    @mock.patch.dict(os.environ, {'RENDER': 'true'})
    def test_render_request_without_the_header_is_still_limited(self):
        self.assertEqual(self._statuses(11)[-1], 429)

    def test_header_is_ignored_outside_render(self):
        os.environ.pop('RENDER', None)
        for i in range(10):
            self._statuses(1, HTTP_CF_CONNECTING_IP=f'203.0.113.{i}')
        response = self.client.post('/convert/', HTTP_CF_CONNECTING_IP='203.0.113.99')
        self.assertEqual((response.status_code, response.json()['error']), (429, 'busy'))


class ConversionSlotTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media = media.name
        settings_override = override_settings(MEDIA_ROOT=self.media)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def _convert(self, name, content):
        return self.client.post('/convert/', {'document': SimpleUploadedFile(name, content)})

    @mock.patch.object(views, '_SLOT_WAIT', 0)
    def test_running_ocr_does_not_block_other_documents(self):
        with views._OCR_SLOT:
            self.assertEqual(self._convert('a.txt', b'hello').status_code, 200)

    @mock.patch.object(views, '_SLOT_WAIT', 0)
    def test_second_ocr_is_told_to_retry_and_its_upload_is_deleted(self):
        with views._OCR_SLOT:
            response = self._convert('a.png', b'\x89PNG\r\n\x1a\n')
        self.assertEqual((response.status_code, response.json()['error']), (503, 'busy'))
        self.assertEqual(os.listdir(os.path.join(self.media, 'uploads')), [])

    def test_stuck_conversion_restarts_the_worker(self):
        restarted = threading.Event()
        with mock.patch.object(views, '_SLOT_MAX', 0.01), \
                mock.patch.object(views, '_restart_worker', restarted.set):
            with views._slot(threading.Lock()):
                self.assertTrue(restarted.wait(5))

    def test_finished_conversion_frees_the_slot_and_never_restarts(self):
        lock = threading.Lock()
        with mock.patch.object(views, '_SLOT_MAX', 0.05), \
                mock.patch.object(views, '_restart_worker') as restart:
            with views._slot(lock):
                pass
            self.assertFalse(threading.Event().wait(0.2))
        restart.assert_not_called()
        self.assertFalse(lock.locked())

    def test_large_upload_is_not_held_in_memory(self):
        # Several requests run at once now; 50 MB each would not fit in RAM.
        with mock.patch.object(views.default_storage, 'save', side_effect=OSError) as save:
            with self.assertRaises(OSError):
                self._convert('a.txt', b'a' * 5_000_000)
        self.assertTrue(hasattr(save.call_args.args[1], 'temporary_file_path'))


class ImageLimitTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def _png(self, size):
        path = os.path.join(self.tmp, 'in.png')
        Image.new('1', size).save(path)
        return path

    # Any existing file passes for tesseract: these images must never reach it.
    @mock.patch.object(views, '_TESSERACT', sys.executable)
    def test_oversized_image_is_refused_without_running_tesseract(self):
        with mock.patch.object(views, '_run_tesseract') as run:
            result = views._tesseract_ocr(self._png((10000, 5000)))
        run.assert_not_called()
        self.assertEqual(result, ('', True))

    @mock.patch.object(views, '_TESSERACT', sys.executable)
    def test_unreadable_image_is_refused_without_running_tesseract(self):
        path = os.path.join(self.tmp, 'bad.png')
        with open(path, 'wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n')
        with mock.patch.object(views, '_run_tesseract') as run:
            result = views._tesseract_ocr(path)
        run.assert_not_called()
        self.assertEqual(result, ('', False))

    def test_600dpi_a4_scan_is_still_accepted(self):
        out = views._prepare_for_ocr(self._png((4960, 7016)), self.tmp)
        with Image.open(out) as img:
            self.assertEqual(max(img.size), views._OCR_MAX_DIMENSION)


    @skipUnless(os.path.exists(views._PDFTOPPM), 'needs poppler')
    def test_huge_pdf_page_is_rendered_at_a_fixed_size(self):
        # Pillow writes one point per pixel at 72 DPI, so 0.01 DPI makes this
        # 1x1 image a 7200-point (100-inch) page: 15000x15000 px at 150 DPI.
        path = os.path.join(self.tmp, 'huge.pdf')
        Image.new('L', (1, 1)).save(path, resolution=0.01)
        sizes = []

        def record_size(image_path, timeout):
            with Image.open(image_path) as img:
                sizes.append(img.size)
            return 'text', False

        with mock.patch.object(views, '_tesseract_ocr', record_size):
            views._pdf_ocr(path)
        self.assertEqual(sizes, [(views._PDF_RENDER_SIZE, views._PDF_RENDER_SIZE)])


@skipUnless(os.path.exists(views._PDFTOPPM), 'needs poppler')
class PartialPdfTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings_override = override_settings(MEDIA_ROOT=tmp.name)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def _convert_scan(self, pages, ocr_result=('text', False)):
        pdf = io.BytesIO()
        page = Image.new('L', (100, 100), 255)
        page.save(pdf, 'PDF', save_all=True, append_images=[page] * (pages - 1))
        upload = SimpleUploadedFile('scan.pdf', pdf.getvalue())
        with mock.patch.object(views, '_tesseract_ocr', return_value=ocr_result):
            return self.client.post('/convert/', {'document': upload}).json()

    def test_scan_over_the_page_limit_is_reported_as_partial(self):
        result = self._convert_scan(views._PDF_OCR_MAX_PAGES + 1)
        self.assertEqual(result['content'].count('text'), views._PDF_OCR_MAX_PAGES)
        self.assertIs(result['partial'], True)

    def test_scan_at_the_page_limit_is_complete(self):
        self.assertIs(self._convert_scan(views._PDF_OCR_MAX_PAGES)['partial'], False)

    def test_scan_that_ran_out_of_time_is_reported_as_partial(self):
        self.assertIs(self._convert_scan(2, ('text', True))['partial'], True)

    def test_time_running_out_after_the_last_page_is_not_partial(self):
        clock = [0]

        def slow_ocr(image_path, timeout):
            clock[0] = views._OCR_TIME_BUDGET - 1
            return 'text', False

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'one.pdf')
            Image.new('L', (100, 100), 255).save(path)
            with mock.patch.object(views, '_tesseract_ocr', slow_ocr), \
                    mock.patch.object(views.time, 'monotonic', lambda: clock[0]):
                self.assertEqual(views._pdf_ocr(path), ('text', False))

    def test_long_scan_without_any_text_is_still_an_error(self):
        result = self._convert_scan(views._PDF_OCR_MAX_PAGES + 1, ('', False))
        self.assertEqual(result['error'], 'no_content')


def _text_pdf(pages):
    """A PDF with a real text layer, which Pillow can't make."""
    line = b'BT /F 12 Tf 50 700 Td (Hello world, this page has a text layer) Tj ET'
    kids = b' '.join(b'%d 0 R' % n for n in range(4, 4 + pages))
    objects = [
        b'<</Type/Catalog/Pages 2 0 R>>',
        b'<</Type/Pages/MediaBox[0 0 595 842]/Resources<</Font<</F<</Type/Font/Subtype/Type1'
        b'/BaseFont/Helvetica>>>>>>/Count %d/Kids[%s]>>' % (pages, kids),
        b'<</Length %d>>stream\n%s\nendstream' % (len(line), line),
    ] + [b'<</Type/Page/Parent 2 0 R/Contents 3 0 R>>'] * pages
    pdf, offsets = b'%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b'%d 0 obj%s endobj\n' % (number, body)
    size = len(objects) + 1
    rows = b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
    return pdf + b'xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % (
        size, rows, size, len(pdf))


class TokenEstimateTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def _convert(self, name, data):
        result = self.client.post('/convert/', {'document': SimpleUploadedFile(name, data)}).json()
        if result['tokens'] is not None:
            result['tokens'] = {
                row['ai']: (row['original'], row['md'], row['up_to']) for row in result['tokens']
            }
        return result

    def _convert_images(self, name, size, text, pages=1):
        data = io.BytesIO()
        page = Image.new('L', size, 255)
        more = {'save_all': True, 'append_images': [page] * (pages - 1)} if name.endswith('.pdf') else {}
        page.save(data, os.path.splitext(name)[1][1:].upper(), **more)
        with mock.patch.object(views, '_tesseract_ocr', return_value=(text, False)):
            return self._convert(name, data.getvalue())

    def test_pdf_with_text_by_model(self):
        result = self._convert('a.pdf', _text_pdf(3))
        self.assertEqual(result['content'].count('Hello world'), 3)
        size = len(result['content'])
        md = {ratio: math.ceil(size / ratio) for ratio in (2.7, 4.1, 3.8)}
        self.assertEqual(result['tokens'], {
            'Claude': (3 * 1568 + md[2.7], md[2.7], False),
            'GPT-6': (3 * 3000 + md[4.1], md[4.1], True),
            'Gemini Carbon, Neon, Hydrogen': (3 * 560 + md[3.8], md[3.8], False),
            'Gemini Helium, Gemini 3': (3 * 560, md[3.8], False),  # the text is free
        })

    @skipUnless(os.path.exists(views._PDFTOPPM), 'needs poppler')
    def test_scan_has_no_text_to_charge_besides_the_image(self):
        # Dense text, so some models spend more on the .md: that must show too.
        self.assertEqual(self._convert_images('a.pdf', (100, 100), 'a' * 4104)['tokens'], {
            'Claude': (1568, 1520, False),
            'GPT-6': (3000, 1001, True),
            'Gemini Carbon, Neon, Hydrogen': (560, 1080, False),
            'Gemini Helium, Gemini 3': (560, 1080, False),
        })

    def test_photo_depends_on_its_size(self):
        self.assertEqual(self._convert_images('a.png', (1024, 1024), 'a' * 270)['tokens'], {
            'Claude': (37 * 37, 100, False), 'GPT-6': (1229, 66, True), 'Gemini': (1120, 72, False),
        })
        # Bigger photos are scaled down first: the example in Anthropic's docs is 2576x1449.
        for size in ((2576, 1449), (5152, 2898), (3000, 3000)):
            tokens = self._convert_images('a.png', size, 'text')['tokens']
            self.assertEqual((tokens['Claude'][0], tokens['GPT-6'][0]), (4784, 3000), size)

    def test_html_is_charged_with_its_markup(self):
        html = b'<html><body>' + b'<div class="some-long-class"><p>Hi</p></div>' * 50 + b'</body></html>'
        result = self._convert('a.html', html)
        self.assertEqual(result['tokens']['Claude'][:2], (
            math.ceil(len(html) / 2.7), math.ceil(len(result['content']) / 2.7)))
        self.assertEqual(set(result['tokens']), {'Claude', 'GPT-6', 'Gemini'})

    def test_csv_spends_more_as_markdown(self):
        tokens = self._convert('a.csv', b'name,grade\n' + b'Ana,9\n' * 50)['tokens']
        self.assertEqual(set(tokens), {'Claude', 'Gemini'})  # OpenAI summarizes spreadsheets
        self.assertGreater(tokens['Claude'][1], tokens['Claude'][0])

    @skipUnless(os.path.exists(views._PDFTOPPM), 'needs poppler')
    def test_no_estimate_for_a_partial_conversion(self):
        # The pages left out would count as savings.
        result = self._convert_images('a.pdf', (100, 100), 'text', pages=views._PDF_OCR_MAX_PAGES + 1)
        self.assertIs(result['partial'], True)
        self.assertIsNone(result['tokens'])

    def test_no_estimate_past_the_pages_claude_reads_as_images(self):
        self.assertIsNotNone(self._convert('a.pdf', _text_pdf(100))['tokens'])
        self.assertIsNone(self._convert('a.pdf', _text_pdf(101))['tokens'])

    def test_no_estimate_when_there_is_nothing_to_compare(self):
        self.assertIsNone(self._convert('a.txt', b'Hello world')['tokens'])
        self.assertIsNone(self._convert('a.htm', b'Hello world, plain text only.')['tokens'])

    def test_a_file_that_cannot_be_read_does_not_break_the_conversion(self):
        with tempfile.NamedTemporaryFile(suffix='.pdf') as broken:
            broken.write(b'%PDF-1.4 broken')
            broken.flush()
            self.assertIsNone(token_estimate.estimate(broken.name, '.pdf', 'text'))

    def test_the_page_gets_the_same_rules_for_the_estimate_before_converting(self):
        page = self.client.get('/').content.decode()
        rules = re.search(r'<script id="pdf-rules" type="application/json">(.+?)</script>', page)
        self.assertEqual(json.loads(rules.group(1)), {'maxPages': 100, 'models': token_estimate.PDF_MODELS})


class ZipTests(SimpleTestCase):
    def test_result_names_the_uploaded_file_not_the_server_path(self):
        cache.clear()
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zf:
            zf.writestr('note.txt', 'hello')
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            upload = SimpleUploadedFile('docs.zip', data.getvalue())
            content = self.client.post('/convert/', {'document': upload}).json()['content']
        self.assertNotIn(media, content)
        self.assertIn('`docs.zip`', content)
        self.assertIn('hello', content)


class StaticFilesTests(SimpleTestCase):
    def test_static_files_are_hashed_and_compressed(self):
        with tempfile.TemporaryDirectory() as root, override_settings(STATIC_ROOT=root):
            call_command('collectstatic', interactive=False, verbosity=0)
            url = staticfiles_storage.url('converter/js/app.js')
            self.assertRegex(url, r'app\.[0-9a-f]{12}\.js$')
            self.assertTrue(os.path.exists(
                os.path.join(root, 'converter', 'js', os.path.basename(url) + '.gz')
            ))


@override_settings(STORAGES={  # no need to run collectstatic before the tests
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class PrivacyNoticeTests(SimpleTestCase):
    def _notice(self, language):
        page = self.client.get('/', headers={'accept-language': language}).content.decode()
        return page[page.index('<dialog'):page.index('</dialog>')]

    def test_popup_has_the_notice_in_the_reader_language(self):
        for language, heading in (
            ('en', 'What data is processed and why'),
            ('pt-br', 'Quais dados são tratados e por quê'),
            ('de', 'What data is processed and why'),  # not translated: falls back to English
        ):
            with self.subTest(language):
                notice = self._notice(language)
                self.assertIn(heading, notice)
                self.assertIn('<table>', notice)

    def test_links_in_the_popup_work_and_never_replace_the_app(self):
        # The desktop window has no back button: a link that isn't target=_blank
        # would leave the user stuck on the other page.
        for language in ('en', 'pt-br'):
            with self.subTest(language):
                notice = self._notice(language)
                links = re.findall(r'<a [^>]*>', notice)
                self.assertTrue(links)
                for link in links:
                    target = re.search(r'href="([^"]*)"', link)[1]
                    if target.startswith('#'):
                        self.assertIn(f'id="{target[1:]}"', notice)
                    else:
                        self.assertTrue(target.startswith('https://'), link)
                        self.assertIn('target="_blank"', link)
