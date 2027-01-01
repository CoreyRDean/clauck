"""Synthetic fixtures only. No source files, accounts, GUI, or network."""
import json
import os
import struct
import subprocess
import sys
import unittest
import zlib
from unittest.mock import patch

import evidence_media as media


def pdf(*texts):
    """A page tree with an independent Helvetica text object on every page."""
    kids = b' '.join(b'%d 0 R' % (4 + 2*i) for i in range(len(texts)))
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count %d /Kids [%s] >>' % (len(texts), kids),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'
    ]
    for text in texts:
        commands = b'BT /F1 36 Tf 45 100 Td (%s) Tj ET\n' % text.encode('ascii') if text else b'\n'
        objects += [
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 640 200] '
            b'/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>' % (len(objects)+2),
            b'<< /Length %d >>\nstream\n%sendstream' % (len(commands), commands)
        ]
    raw = b'%PDF-1.4\n'
    offsets = b'0000000000 65535 f \n'
    for i, obj in enumerate(objects, 1):
        offsets += b'%010d 00000 n \n' % len(raw)
        raw += b'%d 0 obj\n%s\nendobj\n' % (i, obj)
    count = len(objects)+1
    return (raw + b'xref\n0 %d\n' % count + offsets +
            b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (count, len(raw)))


def screenshot():
    """Rasterize a tiny synthetic status panel without dependencies or system fonts."""
    glyphs = {
        'S': (15,16,16,14,1,1,30), 'T': (31,4,4,4,4,4,4),
        'A': (14,17,17,31,17,17,17), 'U': (17,17,17,17,17,17,14),
        'R': (30,17,17,30,20,18,17), 'E': (31,16,16,30,16,16,31),
        'D': (30,17,17,17,17,17,30), 'Y': (17,17,17,10,4,4,4),
        ' ': (0,)*7,
    }
    scale, label = 9, 'STATUS READY'
    width = (6*len(label)+12)*scale
    white = b'\x00'+b'\xff'*width
    data = white*48
    for row in range(7):
        line = b'\x00'+b'\xff'*(6*scale)
        for letter in label:
            for mask in (16,8,4,2,1,0):
                line += (b'\x00' if glyphs[letter][row] & mask else b'\xff')*scale
        data += (line+b'\xff'*(6*scale))*scale
    data += white*48
    def chunk(name, body):
        return struct.pack('>I', len(body))+name+body+struct.pack('>I', zlib.crc32(name+body))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR',struct.pack('>IIBBBBB',width,96+7*scale,8,0,0,0,0)) +
            chunk(b'IDAT',zlib.compress(data)) + chunk(b'IEND',b''))


@unittest.skipUnless(sys.platform == 'darwin', 'Native macOS frameworks only')
class NativeTests(unittest.TestCase):
    def test_pdf_preserves_middle_page_and_omissions(self):
        texts = ('FIRST', 'MIDDLE DOCUMENT', 'FINAL')
        result = media.extract(pdf(*texts), 'pdf')
        self.assertEqual([p['number'] for p in result['pages']], [1,2,3])
        self.assertEqual([p['text'].strip() for p in result['pages']], list(texts))
        self.assertEqual({p['method'] for p in result['pages']}, {'pdfkit-text'})
        self.assertTrue(result['omissions'])

    def test_blank_page_keeps_number_and_marks_omission(self):
        result = media.extract(pdf('INTRO', '', 'LAST'), 'pdf')
        self.assertEqual(result['pages'][1]['text'].strip(), '')
        self.assertEqual(result['pages'][2]['number'], 3)
        self.assertTrue(any('2' in note for note in result['omissions']))

    def test_limits_checked_natively(self):
        with patch.object(media, 'MAX_PIXELS', 100), self.assertRaisesRegex(ValueError, 'smaller screenshot'):
            media.extract(screenshot(), 'image')
        with patch.object(media, 'MAX_PAGES', 2), self.assertRaisesRegex(ValueError, 'pages'):
            media.extract(pdf('FIRST','MIDDLE','FINAL'), 'pdf')

    def test_malformed_pdf_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'PDF'):
            media.extract(b'%PDF-1.7\ninvalid\n%%EOF', 'pdf')

    @unittest.skipUnless(os.environ.get('STUDIO_REQUIRE_VISION') == '1',
                         'Set STUDIO_REQUIRE_VISION=1 for real on-device OCR')
    def test_screenshot_native_ocr(self):
        result = media.extract(screenshot(), 'image')
        self.assertEqual(len(result['pages']),1)
        page = result['pages'][0]
        self.assertEqual(page['method'],'vision-ocr')
        self.assertEqual(page['number'],1)
        self.assertRegex(page['text'].upper(), r'STATUS\s+READY')
        self.assertTrue(result['omissions'])


class BoundaryTests(unittest.TestCase):
    def test_missing_or_bad_data_does_not_launch_reader(self):
        for raw, kind in ((None,'pdf'), (b'', 'image'),(screenshot(), 'pdf'), (b'GIF87a', 'image'),
                          (pdf('LAST')[:-12], 'pdf'),(screenshot()[:-1], 'image'), (b'1234', 'audio')):
            with self.subTest(kind=kind), patch.object(media, '_read') as reader, self.assertRaises(ValueError):
                media.extract(raw, kind)
            reader.assert_not_called()
        with patch.object(media, 'MAX_BYTES', 3), self.assertRaisesRegex(ValueError, 'MiB'):
            media.extract(pdf('BIG'), 'pdf')

    def test_platform_unavailable(self):
        with patch.object(sys, 'platform', 'linux'), patch.object(media, '_read') as reader:
            with self.assertRaisesRegex(ValueError,'macOS'):
                media.extract(pdf('OTHER'), 'pdf')
            reader.assert_not_called()

    @patch.object(sys, 'platform', 'darwin')
    def test_ocr_projection_with_simulated_reader_only(self):
        raw = screenshot()
        text = 'STATUS READY'
        response = subprocess.CompletedProcess([], 0, json.dumps([text]).encode())
        with patch.object(subprocess, 'run', return_value=response) as runner:
            result = media.extract(raw,'image')
        self.assertEqual(result['pages'],[dict(number=1,text=text,method='vision-ocr')])
        self.assertTrue(result['omissions'])
        args, kw = runner.call_args
        self.assertEqual(args[0][:4], ['/usr/bin/osascript','-l','JavaScript','-e'])
        self.assertIs(kw['input'], raw)
        self.assertFalse(os.path.exists(kw['cwd']))
        self.assertNotIn(text, repr(args))
        self.assertEqual(kw['timeout'], media.TIMEOUT)

    @patch.object(sys, 'platform', 'darwin')
    def test_error_or_malformed_reply_is_not_evidence(self):
        for stdout in (b'not a result',b'[]',b'[true]',b'["a","b"]',b'["\\u0000"]',b'{"error":"private"}'):
            with patch.object(subprocess, 'run',return_value=subprocess.CompletedProcess([],0,stdout)):
                with self.assertRaises(ValueError) as caught:
                    media.extract(screenshot(),'image')
                self.assertNotIn('private', str(caught.exception))
        with patch.object(media, '_read', return_value={'error':'locked'}), self.assertRaisesRegex(ValueError,'encrypted'):
            media.extract(pdf('LOCKED'), 'pdf')
        with patch.object(media, '_read',return_value={'error':'ocr'}), self.assertRaisesRegex(ValueError,'Vision'):
            media.extract(screenshot(),'image')
        with patch.object(media, 'MAX_TEXT',3), patch.object(media, '_read',return_value=['éé']):
            with self.assertRaisesRegex(ValueError,'4 MiB'):
                media.extract(pdf('LONG'), 'pdf')

    @patch.object(sys, 'platform', 'darwin')
    def test_timeout_and_subprocess_failures_clean_up(self):
        for error in (subprocess.TimeoutExpired('private',1),subprocess.CalledProcessError(1, 'private'),
                      OSError('private')):
            with patch.object(subprocess, 'run', side_effect=error) as runner:
                with self.assertRaises(ValueError) as caught:
                    media.extract(pdf('DRAFT'), 'pdf')
            self.assertFalse(os.path.exists(runner.call_args.kwargs['cwd']))
            self.assertNotIn('private', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
