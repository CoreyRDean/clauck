"""Read already-confirmed bytes with macOS frameworks. No path or grant lookup.

The caller owns confirmation, source identity and screening the extracted text
before persistence or use. Treat all returned text as untrusted evidence.
"""
import json
import re
import subprocess
import sys
import tempfile


MAX_BYTES = 16 * 1024**2
MAX_PAGES = 256
MAX_PIXELS = 24_000_000
MAX_TEXT = 4 * 1024**2
TIMEOUT = 30
_METHOD = {'pdf': 'pdfkit-text', 'image': 'vision-ocr'}
_FAILURE = 'The local media reader failed. Check the file or supply a text copy.'
_MESSAGES = {
    'locked': 'This PDF is encrypted or restricts copying. Choose an unrestricted document.',
    'pdf': 'PDFKit could not read this PDF. Check for missing or damaged pages.',
    'pages': f'This PDF exceeds {MAX_PAGES} pages. Select a smaller document.',
    'image': 'Choose a complete, single-frame PNG or JPEG screenshot.',
    'pixels': f'Choose a smaller screenshot, at most {MAX_PIXELS:,} pixels and 16,384 per side.',
    'ocr': 'Apple Vision could not recognize this screenshot locally. Supply a text copy.',
    'text': 'Extracted text exceeds 4 MiB. Select a smaller document.',
}
# Never interpolate file content in this program. osascript reads the media
# from stdin as NSData. PDFKit has no viewer, action handler or URL to open.
_READER = r"""
ObjC.import('Foundation')
function run(argv) {
  const [kind, pages, pixels, length] = argv
  const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
  let problem = kind
  function error(code) { return JSON.stringify({error:code}) }
  try {
    if (kind === 'pdf') {
      ObjC.import('PDFKit')
      const doc = $.PDFDocument.alloc.initWithData(data)
      if (!doc || doc.isNil()) return error('pdf')
      if (doc.isEncrypted || doc.isLocked || !doc.allowsCopying) return error('locked')
      const count = Number(doc.pageCount)
      if (!Number.isInteger(count) || count < 1) return error('pdf')
      if (count > Number(pages)) return error('pages')
      const result = []
      let total = 0
      for (let i = 0; i < count; i++) {
        const page = doc.pageAtIndex(i)
        if (!page || page.isNil()) return error('pdf')
        const text = ObjC.unwrap(page.string) || ''
        total += text.length
        if (total > Number(length)) return error('text')
        result.push(text)
      }
      return JSON.stringify(result)
    }
    ObjC.import('ImageIO')
    ObjC.import('CoreGraphics')
    const src = $.CGImageSourceCreateWithData(data, null)
    if (!src || Number($.CGImageSourceGetCount(src)) !== 1 ||
        Number($.CGImageSourceGetStatus(src)) !== 0 ||
        Number($.CGImageSourceGetStatusAtIndex(src, 0)) !== 0) return error('image')
    const format = ObjC.unwrap(ObjC.castRefToObject($.CGImageSourceGetType(src)))
    if (!['public.png','public.jpeg'].includes(format)) return error('image')
    const meta = ObjC.castRefToObject($.CGImageSourceCopyPropertiesAtIndex(src, 0, null))
    const width = ObjC.unwrap(meta.objectForKey('PixelWidth'))
    const height = ObjC.unwrap(meta.objectForKey('PixelHeight'))
    const orientation = ObjC.unwrap(meta.objectForKey('Orientation')) || 1
    if (![width,height,orientation].every(v => Number.isInteger(v) && v > 0) ||
        orientation > 8) return error('image')
    if (width > 16384 || height > 16384 || width*height > Number(pixels)) return error('pixels')
    const image = $.CGImageSourceCreateImageAtIndex(src, 0, null)
    if (!image || Number($.CGImageGetWidth(image)) !== width || Number($.CGImageGetHeight(image)) !== height ||
        Number($.CGImageSourceGetStatusAtIndex(src, 0)) !== 0) return error('image')
    problem = 'ocr'
    ObjC.import('Vision')
    const request = $.VNRecognizeTextRequest.alloc.init
    // Keep local screenshot recognition within the existing extraction deadline.
    request.recognitionLevel = $.VNRequestTextRecognitionLevelFast
    request.usesLanguageCorrection = false
    const handler = $.VNImageRequestHandler.alloc.initWithCGImageOrientationOptions(
      image, orientation, $.NSDictionary.dictionary)
    if (!handler.performRequestsError($.NSArray.arrayWithObject(request), null)) return error('ocr')
    const observations = request.results
    if (!observations || observations.isNil()) return error('ocr')
    const lines = []
    let total = 0
    for (let i = 0; i < Number(observations.count); i++) {
      const candidate = observations.objectAtIndex(i).topCandidates(1).firstObject
      if (!candidate || candidate.isNil()) return error('ocr')
      const text = ObjC.unwrap(candidate.string)
      total += text.length + 1
      if (total > Number(length)) return error('text')
      lines.push(text)
    }
    return JSON.stringify([lines.join('\n')])
  } catch (_) { return error(problem) }
}
"""


def _read(raw, kind):
    # Keep framework caches private to this operation, including on timeout.
    args = ['/usr/bin/osascript', '-l', 'JavaScript', '-e', _READER,
            kind, str(MAX_PAGES), str(MAX_PIXELS), str(MAX_TEXT)]
    try:
        with tempfile.TemporaryDirectory(prefix='studio-media-') as root:
            env = {'HOME': root, 'CFFIXED_USER_HOME': root, 'TMPDIR': root,
                   'PATH': '/usr/bin:/bin', 'LC_ALL': 'en_US.UTF-8'}
            reply = subprocess.run(args, input=raw, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, env=env, cwd=root,
                                   timeout=TIMEOUT, check=True)
        if len(reply.stdout) > MAX_TEXT * 6 + 4096:
            raise ValueError
        return json.loads(reply.stdout.decode('utf-8'))
    except subprocess.TimeoutExpired:
        raise ValueError('Local extraction timed out. Choose a smaller source.') from None
    except (OSError, ValueError, subprocess.SubprocessError, RecursionError):
        raise ValueError(_FAILURE) from None


def extract(raw: bytes, kind: str) -> dict:
    """Extract one confirmed PDF or screenshot, with one-based page identities."""
    if type(kind) is not str or kind not in _METHOD:
        raise ValueError('Choose a PDF or a PNG or JPEG screenshot.')
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Choose a nonempty source up to 16 MiB.')
    if kind == 'pdf':
        if not re.match(rb'%PDF-[12]\.[0-9]', raw) or not raw[-1024:].rstrip().endswith(b'%%EOF'):
            raise ValueError(_MESSAGES[kind])
    elif not ((raw.startswith(b'\x89PNG\r\n\x1a\n') and raw.endswith(b'IEND\xaeB\x60\x82')) or
              (raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9'))):
        raise ValueError(_MESSAGES[kind])
    if sys.platform != 'darwin':
        raise ValueError('Local PDF and screenshot extraction requires macOS.')
    result = _read(raw, kind)
    if type(result) is dict and type(result.get('error')) is str:
        raise ValueError(_MESSAGES.get(result['error'], _FAILURE))
    if type(result) is not list or not 1 <= len(result) <= (MAX_PAGES if kind == 'pdf' else 1):
        raise ValueError(_FAILURE)
    notes = (['PDFKit text may miss images, scans, layout or ordering. No page OCR was requested.']
             if kind == 'pdf' else
             ['Fast Vision OCR can misread, reorder or miss text. Check the original screenshot.'])
    pages = []
    total = 0
    for index, text in enumerate(result, 1):
        if type(text) is not str or '\0' in text:
            raise ValueError(_FAILURE)
        try:
            total += len(text.encode('utf-8'))
        except UnicodeError:
            raise ValueError(_FAILURE) from None
        if total > MAX_TEXT:
            raise ValueError(_MESSAGES['text'])
        if not text.strip():
            notes.append(f'Page {index} returned no text. Inspect the original.')
        pages.append(dict(number=index, text=text, method=_METHOD[kind]))
    return dict(pages=pages, omissions=notes)
