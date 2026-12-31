"""Optional loopback knowledge base: python -m uvicorn kb:app --port 8200"""

from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from threading import BoundedSemaphore, Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartException, MultiPartParser

from kb_parse import MAX_BYTES, MAX_CHARS
from ragforge import Chunk, Engine, tokenize


ROOT = Path(__file__).resolve().parent
DOCS = (ROOT / 'docs').resolve()
MAX_DOCUMENTS = 50
MAX_TOTAL = 1_000_000
MAX_FORM = MAX_BYTES + 16 * 1024
MAX_JSON = 8192
PARSER_SLOTS = BoundedSemaphore(2)


class Query(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=500)
    k: int = Field(default=3, ge=1, le=10)


def chunks(name, text):
    """Match ingest's 600/80 windows without writing user filenames to disk."""
    line = 1
    for number, offset in enumerate(range(0, len(text), 520), 1):
        window = text[offset:offset + 600]
        passage = window.strip()
        if passage:
            first = line + window[:len(window) - len(window.lstrip())].count('\n')
            yield Chunk(f'{name}#{number}', name, first, first + passage.count('\n'), passage)
        if offset + 600 >= len(text):
            break
        line += window[:520].count('\n')


def insert(db, name, text):
    count, total = db.execute('SELECT count(*), coalesce(sum(length(text)), 0) FROM documents').fetchone()
    if count >= MAX_DOCUMENTS or total + len(text) > MAX_TOTAL:
        raise HTTPException(413, 'Library limit: 50 documents and 1,000,000 characters.')
    doc = dict(id=uuid4().hex, name=name, chunks=sum(1 for _ in chunks(name, text)))
    try:
        db.execute('INSERT INTO documents VALUES (?, ?, ?, ?, ?)',
                   (doc['id'], name, name.casefold(), doc['chunks'], text))
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'A document with this name already exists.') from None
    return doc


class Library:
    def __init__(self, path):
        self.path = Path(path).resolve()
        if self.path.is_relative_to(DOCS):
            raise ValueError('RAGFORGE_DB must be outside the public docs directory')
        self.lock = Lock()
        self.index = None
        self.ids = ()

    @contextmanager
    def connect(self):
        # Acquire the writer lock before checking quotas or seeding. The table
        # itself, not its row count, records that this database was initialized.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA secure_delete = ON')
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'").fetchone():
                db.execute('CREATE TABLE documents (id TEXT PRIMARY KEY, name TEXT, '
                           'name_key TEXT UNIQUE, chunks INTEGER, text TEXT)')
                for name in ('invoice.md', 'reset.md', 'returns.md', 'shipping.txt'):
                    path = ROOT / 'examples' / 'corpus' / name
                    insert(db, name, path.read_text(encoding='utf-8-sig'))
            yield db

    def add(self, name, raw):
        text = extract(name, raw)
        with self.connect() as db:
            return insert(db, name, text)

    def search(self, query):
        with self.lock:
            with self.connect() as db:
                # Documents are immutable. Check IDs on every query so another
                # process's inserts and deletes also invalidate this snapshot.
                ids = tuple(r[0] for r in db.execute('SELECT id FROM documents ORDER BY rowid'))
                rebuild = self.index is None or self.ids != ids
                if rebuild:
                    docs = db.execute('SELECT name, text FROM documents').fetchall()
            if rebuild:
                self.index = None
                self.index = Engine(chunk for name, text in docs for chunk in chunks(name, text))
                self.ids = ids
            return self.index.search(query.query, k=query.k)

    def delete(self, doc_id):
        with self.lock, self.connect() as db:
            if not db.execute('DELETE FROM documents WHERE id=?', (doc_id,)).rowcount:
                raise HTTPException(404, 'Document not found.')
            self.index = None


def extract(name, raw):
    if (not name or len(name) > 120 or name != name.strip() or name.startswith('.')
            or not name.isprintable() or re.search(r'[\\/:*?"<>|]', name)):
        raise HTTPException(400, 'Use a plain filename of at most 120 characters.')
    suffix = Path(name).suffix.lower()
    if suffix in {'.txt', '.md'}:
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise HTTPException(422, 'Text and Markdown must be UTF-8.') from None
    elif suffix in {'.docx', '.pdf'}:
        try:
            with PARSER_SLOTS:
                result = subprocess.run([sys.executable, str(ROOT / 'kb_parse.py'), suffix],
                                        input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        timeout=12)
        except subprocess.TimeoutExpired:
            raise HTTPException(422, 'Document parsing timed out.') from None
        if result.returncode == 2:
            raise HTTPException(413, 'Document exceeds the page, archive or extracted text limit.')
        if result.returncode:
            raise HTTPException(422, 'Invalid, unsupported or encrypted document.')
        text = result.stdout.decode('utf-8')
    else:
        raise HTTPException(415, 'Choose a .txt, .md, .docx or .pdf file.')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if len(text) > MAX_CHARS:
        raise HTTPException(413, 'Maximum 100,000 extracted characters per document.')
    if not text.strip() or re.search(r'[\x00-\x08\x0b\x0e-\x1f\x7f]', text):
        raise HTTPException(422, 'No usable text. Scans require OCR before upload.')
    return text


class TooLarge(MultiPartException):
    """Let Starlette close partial spool files when rejecting an upload."""


async def limited(request, limit):
    length = request.headers.get('content-length')
    if length is not None:
        if not re.fullmatch(r'[0-9]{1,18}', length):
            raise HTTPException(400, 'Invalid content length.')
        if int(length) > limit:
            raise HTTPException(413, 'Request body too large.')
    async for block in request.stream():
        limit -= len(block)
        if limit < 0:
            raise TooLarge('Request body too large.')
        yield block


class UploadParser(MultiPartParser):
    # Starlette's max_part_size only applies to non-file fields.
    size = 0
    complete = False

    def on_part_data(self, data, start, end):
        self.size += end - start
        if self.size > MAX_BYTES:
            raise TooLarge('Maximum file size is 2 MiB.')
        super().on_part_data(data, start, end)

    def on_end(self):
        self.complete = True


async def read_upload(request):
    if request.headers.get('content-type', '').partition(';')[0].lower() != 'multipart/form-data':
        raise HTTPException(415, 'Expected multipart/form-data.')
    parser = UploadParser(request.headers, limited(request, MAX_FORM), max_files=1, max_fields=0)
    try:
        form = await parser.parse()
        if not parser.complete or 'file' not in form:
            raise HTTPException(400, 'Expected one complete file field.')
        upload = form['file']
        return upload.filename, await upload.read(MAX_BYTES + 1)
    except TooLarge as error:
        raise HTTPException(413, error.message) from None
    except (MultiPartException, MultipartParseError, LookupError, ValueError):
        raise HTTPException(400, 'Malformed upload. Send one file field.') from None
    finally:
        # Malformed or truncated multipart bodies may never produce a FormData.
        for spool in parser._files_to_close_on_error:
            spool.close()


async def read_query(request):
    if request.headers.get('content-type', '').partition(';')[0].lower() != 'application/json':
        raise HTTPException(415, 'Expected application/json.')
    try:
        body = bytearray()
        async for block in limited(request, MAX_JSON):
            body.extend(block)
        return Query.model_validate_json(body)
    except TooLarge:
        raise HTTPException(413, 'Query body too large.') from None
    except ValidationError:
        raise HTTPException(422, 'Expected query (1–500 characters) and optional k (1–10).') from None


def answer(query, hits):
    terms = set(tokenize(query))

    def relevance(line):
        return len(terms.intersection(tokenize(line))), not line.startswith('#')

    lines = []
    for i, hit in enumerate(hits, 1):
        candidates = (s.strip() for s in hit['text'].splitlines() if s.strip())
        lines.append(f'[{i}] {max(candidates, key=relevance)}')
    return '\n\n'.join(lines) or 'No matching passages.'


def create_app(path=None):
    library = Library(path or os.getenv('RAGFORGE_DB') or ROOT / 'data' / 'kb.sqlite3')
    api = FastAPI(openapi_url=None)

    @api.middleware('http')
    async def local_only(request, call_next):
        headers = request.headers
        host = headers.get('host', '').lower()
        match = re.fullmatch(r'(?:localhost|127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?', host)
        if (not match or len(headers.getlist('host')) != 1
                or not 1 <= int(match[1] or 80) <= 65535):
            return JSONResponse({'detail': 'Invalid host.'}, 400)
        origins = headers.getlist('origin')
        if ((origins and origins != [f'{request.url.scheme}://{host}'])
                or headers.get('sec-fetch-site', 'none') not in {'none', 'same-origin'}):
            return JSONResponse({'detail': 'Cross-origin access denied.'}, 403)
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @api.get('/api/info')
    async def info():
        return {'service': 'ragforge'}

    @api.get('/api/documents')
    def documents():
        with library.connect() as db:
            return [dict(row) for row in db.execute('SELECT id, name, chunks FROM documents ORDER BY rowid')]

    @api.post('/api/documents')
    async def upload(request: Request):
        name, raw = await read_upload(request)
        return await run_in_threadpool(library.add, name, raw)

    @api.delete('/api/documents/{doc_id}', status_code=204)
    def delete(doc_id: str):
        library.delete(doc_id)

    @api.post('/api/search')
    async def search(request: Request):
        return await run_in_threadpool(library.search, await read_query(request))

    @api.post('/api/ask')
    async def ask(request: Request):
        query = await read_query(request)
        hits = await run_in_threadpool(library.search, query)
        return {'answer': answer(query.query, hits), 'hits': hits}

    api.mount('/', StaticFiles(directory=DOCS, html=True))
    return api


app = create_app()
