"""Extract only text from a bounded in-memory document. Never unpack to disk."""

from io import BytesIO
from pathlib import PurePosixPath
import stat
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 100_000
MAX_EXPANDED = 10 * 1024 * 1024


def join_lines(lines):
    parts = []
    size = 0
    for line in lines:
        size += len(line) + bool(parts)
        if size > MAX_CHARS:
            raise OverflowError
        parts.append(line)
    return '\n'.join(parts)


def docx_lines(stream):
    from lxml import etree

    with ZipFile(stream) as archive:
        entries = archive.infolist()
        if len(entries) > 256 or sum(i.file_size for i in entries) > MAX_EXPANDED:
            raise OverflowError
        names = set()
        for item in entries:
            name = item.orig_filename
            if (name in names or name != item.filename or name.startswith('/')
                    or ':' in name or '\\' in name or '..' in PurePosixPath(name).parts
                    or item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)
                    or item.compress_type not in {ZIP_STORED, ZIP_DEFLATED}):
                raise ValueError
            names.add(name)
        if '[Content_Types].xml' not in names:
            raise ValueError
        # Parse body paragraphs (including table cells), never relationships,
        # macros, embedded objects or external resources.
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        # Bound inflation even if a forged directory entry understates its size.
        with archive.open('word/document.xml') as body:
            root = etree.fromstring(body.read(MAX_EXPANDED + 1), parser)
        w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        if root.getroottree().docinfo.doctype or root.tag != w + 'document':
            raise ValueError
        whitespace = {w + 'tab': '\t', w + 'br': '\n', w + 'cr': '\n'}
        for paragraph in root.iter(w + 'p'):
            yield ''.join((node.text or '') if node.tag == w + 't' else whitespace.get(node.tag, '')
                          for node in paragraph.iter())


def pdf_pages(stream):
    from pypdf import PdfReader

    if stream.read(5) != b'%PDF-':
        raise ValueError
    stream.seek(0)
    reader = PdfReader(stream, strict=True, xref_stream_maximum_entries=100_000)
    if reader.is_encrypted:
        raise ValueError
    if reader.root_object['/Pages']['/Count'] > 100 or len(reader.pages) > 100:
        raise OverflowError
    for page in reader.pages:
        yield page.extract_text()


def main():
    # Run complex parsers in a short-lived worker with a parent-side deadline.
    if sys.platform.startswith('linux'):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        return 2
    parser = {'.pdf': pdf_pages, '.docx': docx_lines}[sys.argv[1]]
    try:
        text = join_lines(parser(BytesIO(raw)))
        sys.stdout.buffer.write(text.encode('utf-8'))
    except (OverflowError, MemoryError):
        return 2
    except Exception:
        # Third-party parser exceptions may contain file data or local paths.
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
