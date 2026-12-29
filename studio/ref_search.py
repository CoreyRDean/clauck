"""Literal search within an approved in-memory UTF-8 snapshot."""

import heapq
import re


_QUERY_BYTES = 256
_CHUNK = 65536
# Case folding can expand one character to three. Each source character
# takes at most four UTF-8 bytes. Include a whole match across chunk edges.
_OVERLAP = 3 * 4 * _QUERY_BYTES
_EXCERPT = 512


def _boundary(data, offset):
    """Round down to a UTF-8 character boundary in validated data."""
    offset = min(offset, len(data))
    while offset < len(data) and data[offset] & 0xc0 == 0x80:
        offset -= 1
    return offset


def _byte_offset(text, index):
    """Map a case-folded index back to its original character's first byte."""
    if text.isascii():
        return index
    offset = 0
    while len(text) > 1:
        middle = len(text) // 2
        left = text[:middle]
        length = len(left.casefold())
        if index < length:
            text = left
        else:
            index -= length
            offset += len(left.encode())
            text = text[middle:]
    return offset


def _match(name, data, phrase, literal, words):
    """Rank each document once. Prefer a phrase over separated terms."""
    title = name.casefold()
    title_hit = phrase in title
    terms = {word for word in words if word not in title}
    anchor = None
    for i in range(0, len(data), _CHUNK):
        lower = _boundary(data, i)
        upper = _boundary(data, i + _CHUNK + _OVERLAP)
        text = data[lower:upper].decode()
        folded = text.casefold()
        hit = literal.search(folded)
        if hit:
            return (0 if title_hit else 2, name, lower + _byte_offset(text, hit.start()))
        if title_hit or not terms or phrase in words:
            continue
        first = len(folded)
        for word in tuple(terms):
            hit = words[word].search(folded)
            if hit:
                terms.remove(word)
                first = min(first, hit.start())
            elif upper == len(data):
                return None
        if first < len(folded) and anchor is None:
            anchor = lower + _byte_offset(text, first)
        if upper == len(data):
            break
    if title_hit:
        return (1, name, 0)
    if not terms:
        return (3, name, anchor or 0)
    return None


class Search:
    """Use opaque IDs only. All offsets and read limits are in bytes."""

    def __init__(self, documents: dict[str, bytes]):
        self._documents = dict(documents)
        for name, data in self._documents.items():
            if type(name) is not str or not name or type(data) is not bytes:
                raise ValueError('Expected a document ID and immutable bytes.')
            try:
                name.encode()
                data.decode()
            except UnicodeError:
                raise ValueError('Invalid UTF-8 document or ID.') from None

    def query(self, query: str, limit: int = 8) -> list[dict]:
        """Return one excerpt per ID. All space-separated terms must match."""
        if type(limit) is not int or not 1 <= limit <= 16:
            raise ValueError('Request 1 to 16 results.')
        if (type(query) is not str or len(query) > _QUERY_BYTES or
                not query.strip() or len(query.encode()) > _QUERY_BYTES):
            raise ValueError('Enter a nonempty query of up to 256 UTF-8 bytes.')
        phrase = query.strip().casefold()
        # Python 3.9 str.find can rescan long repeated prefixes at each byte.
        # Use the regex engine's prefix table with fully escaped literals.
        literal = re.compile(re.escape(phrase))
        words = {word: re.compile(re.escape(word)) for word in phrase.split()}
        matches = (_match(name, data, phrase, literal, words)
                   for name, data in self._documents.items())
        hits = []
        for _, name, offset in heapq.nsmallest(limit, filter(None, matches)):
            data = self._documents[name]
            # Round the final page up so the last character stays in the excerpt.
            start = max(0, min(offset - 96, len(data) - _EXCERPT))
            while start < len(data) and data[start] & 0xc0 == 0x80:
                start += 1
            page = self.read(name, start, _EXCERPT)
            del page['total']
            hits.append(page)
        return hits

    def read(self, id: str, start: int = 0, limit: int = 4096) -> dict:
        """Return the exact half-open range [start, end). Resume at end."""
        if type(id) is not str or id not in self._documents:
            raise ValueError('Unknown document ID.')
        data = self._documents[id]
        if type(start) is not int or not 0 <= start <= len(data) or _boundary(data, start) != start:
            raise ValueError('Start must be a UTF-8 boundary within the document.')
        if type(limit) is not int or not 1 <= limit <= 8192:
            raise ValueError('Request 1 to 8192 bytes.')
        end = _boundary(data, start + limit)
        if start == end < len(data):
            raise ValueError('Increase the byte limit to fit the first character.')
        return dict(id=id, start=start, end=end, text=data[start:end].decode(), total=len(data))
