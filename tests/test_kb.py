import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import kb
from ragforge import Engine, ingest


BASE = 'http://127.0.0.1:8200'
DOCS = '/api/documents'


def docx(extra=None, prefix=''):
    stream = io.BytesIO()
    with ZipFile(stream, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/document.xml', prefix + '''
            <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
              <w:body><w:p><w:r><w:t>Heading</w:t></w:r></w:p>
              <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Quartz</w:t></w:r><w:r><w:t> ore</w:t></w:r>
              </w:p></w:tc></w:tr></w:tbl></w:body>
            </w:document>''')
        for name, body in (extra or {}).items():
            archive.writestr(name, body)
    return stream.getvalue()


def pdf(blank=False, encrypted=False):
    stream = io.BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    if not blank:
        font = DictionaryObject({NameObject(k): NameObject(v) for k, v in
                                 [('/Type', '/Font'), ('/Subtype', '/Type1'), ('/BaseFont', '/Helvetica')]})
        page['/Resources'][NameObject('/Font')] = DictionaryObject({NameObject('/F1'): font})
        data = DecodedStreamObject()
        data.set_data(b'BT /F1 12 Tf 20 100 Td (Citrine) Tj ET')
        page[NameObject('/Contents')] = data
    if encrypted:
        writer.encrypt('locked')
    writer.write(stream)
    return stream.getvalue()


class KnowledgeBase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'store' / 'kb.sqlite'
        self.client = self.enterContext(TestClient(kb.create_app(self.db), base_url=BASE))

    def upload(self, name, data):
        return self.client.post(DOCS, files={'file': (name, data)})

    def test_seed_matches_engine_and_citations(self):
        self.assertEqual(self.client.get('/api/info').json(), {'service': 'ragforge'})
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(len(self.client.get(DOCS).json()), 4)
        engine = Engine(ingest(kb.ROOT / 'examples' / 'corpus'))
        for query in ('reset password link', 'return shipping', '发票', 'zzzunknown'):
            payload = {'query': query}
            hits = self.client.post('/api/search', json=payload).json()
            self.assertEqual(hits, engine.search(query, k=3))
            answer = self.client.post('/api/ask', json=payload).json()
            self.assertEqual(answer['hits'], hits)
            if hits:
                quotes = answer['answer'].split('\n\n')
                self.assertEqual(len(quotes), len(hits))
                for i, quote in enumerate(quotes, 1):
                    self.assertTrue(quote.startswith(f'[{i}] '))
                    self.assertIn(quote[4:], hits[i - 1]['text'])
            else:
                self.assertEqual(answer['answer'], 'No matching passages.')

    def test_upload_lines_persistence_and_empty_restart(self):
        raw = ('\r\n' + 'a' * 510 + '\r\n  蓝宝石\r\n' + 'x' * 600).encode('utf-8-sig')
        doc = self.upload('测试.MD', raw).json()
        self.assertEqual(doc['chunks'], 2)
        self.assertEqual(self.upload('测试.md', b'clash').status_code, 409)
        with TestClient(kb.create_app(self.db), base_url=BASE) as other:
            docs = other.get(DOCS).json()
            self.assertIn(doc, docs)
            results = self.client.post('/api/search', json={'query': '蓝宝石'}).json()
            self.assertEqual(results[0]['source'], doc['name'])
            self.assertEqual((results[0]['start_line'], results[0]['end_line']), (2, 4))
            for item in docs:
                path = DOCS + '/' + item['id']
                self.assertEqual(other.delete(path).status_code, 204)
                self.assertEqual(other.delete(path).status_code, 404)
        self.assertEqual(self.client.post('/api/search', json={'query': '蓝宝石'}).json(), [])
        with TestClient(kb.create_app(self.db), base_url=BASE) as other:
            self.assertEqual(other.get(DOCS).json(), [])

    def test_real_pdf_and_docx_extraction(self):
        for name, data, term in [('paper.pdf', pdf(), 'Citrine'), ('gems.docx', docx(), 'Quartz ore')]:
            response = self.upload(name, data)
            self.assertEqual(response.status_code, 200, response.text)
            result = self.client.post('/api/ask', json={'query': term, 'k': 1}).json()
            self.assertEqual(result['answer'], '[1] ' + term)
            self.assertEqual(result['hits'][0]['source'], name)

    def test_bad_containers(self):
        for raw in [pdf(blank=True), pdf(encrypted=True), b'not a pdf']:
            self.assertEqual(self.upload('a.pdf', raw).status_code, 422)
        for raw in [b'oops', docx({'../x': b'x'}), docx(prefix='<!DOCTYPE root>')]:
            self.assertEqual(self.upload('a.docx', raw).status_code, 422)
        for extra in [{str(i): b'' for i in range(255)}, {'huge': b'x' * kb.MAX_BYTES * 5}]:
            self.assertEqual(self.upload('a.docx', docx(extra)).status_code, 413)
        self.assertFalse(self.db.exists())

    def test_upload_validation_and_limits(self):
        for name, raw, code in [('../x.txt', b'x', 400), ('bad.html', b'hi', 415), ('a.txt', b'\xff', 422),
                                ('empty.md', b' ', 422), ('bin.txt', b'a\0b', 422),
                                ('long.txt', b'x' * (kb.MAX_CHARS + 1), 413),
                                ('big.pdf', b'x' * (kb.MAX_BYTES + 1), 413)]:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, raw).status_code, code)
        self.assertEqual(self.client.post(DOCS, files={'other': ('a.txt', b'x')}).status_code, 400)
        files = [('file', ('a.txt', b'a')), ('file', ('b.txt', b'b'))]
        self.assertEqual(self.client.post(DOCS, files=files).status_code, 400)
        self.assertFalse(self.db.exists())
        self.client.get(DOCS)
        with patch.object(kb, 'MAX_DOCUMENTS', 4):
            self.assertEqual(self.upload('a.txt', b'text').status_code, 413)
        with patch.object(kb, 'MAX_TOTAL', 100):
            self.assertEqual(self.upload('a.txt', b'text').status_code, 413)
        self.assertEqual(len(self.client.get(DOCS).json()), 4)

    def test_streaming_size_checks_precede_parsing(self):
        headers = {'Content-Type': 'multipart/form-data; boundary=x'}
        with patch.object(kb.UploadParser, 'on_part_data', side_effect=AssertionError):
            oversized = b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.txt"\r\n\r\n'
            oversized += b'x' * kb.MAX_FORM
            for content in (oversized, iter([oversized])):
                response = self.client.post(DOCS, headers=headers, content=content)
                self.assertEqual(response.status_code, 413)

    def test_query_host_origin_and_storage_guards(self):
        for body in [{}, {'query': '  '}, {'query': 'q' * 501}, {'query': 'a', 'k': True},
                     {'query': 'a', 'k': 11}, {'query': 'a', 'k': 0}]:
            self.assertEqual(self.client.post('/api/search', json=body).status_code, 422)
        self.assertEqual(self.client.post('/api/ask', json={'query': 'a' * 8192}).status_code, 413)
        for host in ['evil.com', 'localhost.evil', '127.0.0.1:88888']:
            self.assertEqual(self.client.get(DOCS, headers={'Host': host}).status_code, 400)
        for origin in ['null', 'http://evil.test', 'http://127.0.0.1:8100']:
            self.assertEqual(self.client.get(DOCS, headers={'Origin': origin}).status_code, 403)
        self.assertEqual(self.client.get(DOCS, headers={'Origin': BASE}).status_code, 200)
        with self.assertRaises(ValueError):
            kb.create_app(kb.DOCS / 'unsafe.db')


if __name__ == '__main__':
    unittest.main()
