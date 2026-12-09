"""Invented fixtures only; never reads local archives or downloads weights."""
import hashlib
from http.client import HTTPConnection
from http.server import HTTPServer
import json
from pathlib import Path
import random
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from PIL import Image
from common import atomic, digest, label, metrics, prediction
from prepare import prepare
from review import Review, handler

class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name).resolve()
        self.archive=self.root/'archive';self.archive.mkdir()
        (self.archive/'.lock').touch(mode=0o600)
        (self.archive/'exports/unknown-date').mkdir(parents=True)
        db=sqlite3.connect(self.archive/'catalog.sqlite')
        db.executescript('CREATE TABLE assets(id INTEGER PRIMARY KEY, sha256 TEXT, size_bytes INTEGER, media_type TEXT); CREATE TABLE copy_verifications(asset_id INTEGER, relative_path TEXT, status TEXT, expected_sha256 TEXT, reread_sha256 TEXT, expected_size INTEGER, reread_size INTEGER);')
        for n in range(10):
            rng=random.Random(n)
            image=Image.new('RGB',(90,80));image.putdata([(rng.randrange(256),rng.randrange(256),rng.randrange(256)) for _ in range(7200)])
            tmp=self.root/'synthetic.jpg';image.save(tmp,quality=90,exif=b'Exif\x00\x00')
            sha=digest(tmp);size=tmp.stat().st_size;relative='unknown-date/'+sha+'.jpg'
            tmp.rename(self.archive/'exports'/relative)
            db.execute('INSERT INTO assets VALUES(?,?,?,?)',(n,sha,size,'jpg'))
            db.execute('INSERT INTO copy_verifications VALUES(?,?,?,?,?,?,?)',(n,relative,'verified',sha,sha,size,size))
        db.commit();db.close()
        self.run=self.root/'run'

    def tearDown(self):self.tmp.cleanup()
    def prepare(self):prepare(self.archive,self.run,count=6,development=2)
    def good(self):return dict(meme='no',types=['photo'],decision='keep',language='none')

    def test_sample_reproducible_disjoint_and_source_unchanged(self):
        before={p.relative_to(self.archive):(digest(p),p.stat().st_mtime_ns) for p in self.archive.rglob('*') if p.is_file()}
        self.prepare();other=self.root/'other';prepare(self.archive,other,count=6,development=2)
        first=json.loads((self.run/'manifest.json').read_text())
        self.assertEqual(first,json.loads((other/'manifest.json').read_text()))
        self.assertEqual([i['split'] for i in first['items']],['development']*2+['evaluation']*4)
        hashes=[int(i['dhash'],16) for i in first['items']]
        self.assertTrue(all((a^b).bit_count()>6 for n,a in enumerate(hashes) for b in hashes[n+1:]))
        after={p.relative_to(self.archive):(digest(p),p.stat().st_mtime_ns) for p in self.archive.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        for p in (self.run/'images').glob('*.jpg'):
            with Image.open(p) as im:self.assertFalse(im.getexif());self.assertNotIn('icc_profile',im.info)

    def test_corrupted_verified_export_stops(self):
        for p in (self.archive/'exports').rglob('*.jpg'):p.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'OUTPUT_DIGEST'):self.prepare()

    def test_destination_overlap_rejected(self):
        with self.assertRaisesRegex(ValueError,'OVERLAP'):prepare(self.archive,self.archive/'run',count=1,development=1)

    def test_labels_persist_freeze_without_predictions(self):
        self.prepare();review=Review(self.run)
        with self.assertRaisesRegex(ValueError,'INCOMPLETE'):review.freeze('development')
        for ident in ('S001','S002'):review.save(dict(id=ident,label=self.good()))
        review=Review(self.run);review.freeze('development')
        with self.assertRaisesRegex(ValueError,'FROZEN'):review.save(dict(id='S001',label=self.good()))
        self.assertTrue(Review(self.run).state['frozen']['development'])
        self.assertFalse((self.run/'development-output').exists())

    def test_strict_labels_and_model_json(self):
        for bad in (dict(self.good(),types=[]),dict(self.good(),decision='delete'),dict(self.good(),extra=True)):
            with self.assertRaises(ValueError):label(bad)
        for bad in ('```json {} ```','{"meme": "yes"}',json.dumps(dict(meme='yes',types=['person-identity'],language='none',reason='x'))):
            with self.assertRaises(ValueError):prediction(bad)

    def test_unfrozen_labels_do_not_create_model_outputs(self):
        from run_model import execute
        self.prepare()
        with patch('run_model.Path.home',return_value=self.root):
            with self.assertRaises(FileNotFoundError):execute(self.root,self.run,'development')
        self.assertFalse((self.run/'development-output').exists())
        self.assertFalse((self.run/'inference-lock.json').exists())

    def test_metrics_count_abstention_as_missed_meme(self):
        truth={'a':dict(self.good(),meme='yes'),'b':self.good(),'c':dict(self.good(),meme='yes')}
        report=metrics(truth,{'a':{'prediction':{'meme':'yes'}},'b':{'prediction':{'meme':'yes'}},'c':{'prediction':None}})
        self.assertEqual(report['precision'],.5);self.assertEqual(report['recall'],.5)
        self.assertEqual(report['false_memes_on_kept_non_memes'],1)
        self.assertIsNone(metrics({}, {})['precision'])

    def test_review_escapes_model_text_and_excludes_held_out(self):
        from render_review import render
        self.prepare();review=Review(self.run)
        for ident in ('S001','S002'):review.save(dict(id=ident,label=self.good()))
        review.freeze('development')
        output=self.run/'development-output';output.mkdir()
        atomic(output/'evaluation-context.json',dict(frozen_sha256=digest(self.run/'development-frozen.json')))
        results={i:dict(seconds=1,prediction=dict(meme='no',types=['photo'],language='none',reason='<script>bad()</script>')) for i in ('S001','S002')}
        atomic(output/'results.json',dict(results=results))
        report=metrics({i:self.good() for i in results},results)
        report.update(median_seconds=1,p95_seconds=1)
        atomic(output/'evaluation.json',report)
        page=render(self.run,'development').read_text()
        self.assertNotIn('<script>bad()',page)
        self.assertIn('&lt;script&gt;bad()',page)
        self.assertNotIn('S003',page)
        self.assertNotIn(str(self.archive),page)
        self.assertEqual(page.count('<article '),2)

    def test_http_token_origin_paths_and_content(self):
        self.prepare();review=Review(self.run)
        server=HTTPServer(('127.0.0.1',0),handler(review));server.expected_host='127.0.0.1:'+str(server.server_port)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def request(path,method='GET',data=None,headers=None):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            conn.request(method,path,body=json.dumps(data) if data else None,headers=headers or {})
            r=conn.getresponse();code=r.status;body=r.read();conn.close();return code,body
        try:
            self.assertEqual(request('/')[0],404)
            self.assertEqual(request(review.prefix+'../manifest.json')[0],404)
            code,body=request(review.prefix+'state');self.assertEqual(code,200)
            self.assertNotIn(str(self.archive).encode(),body);self.assertNotIn(b'sha256',body)
            self.assertEqual(request(review.prefix+'image/S001')[0],200)
            self.assertEqual(request(review.prefix+'state',headers={'Host':'evil.invalid'})[0],404)
            data=dict(id='S001',label=self.good())
            self.assertEqual(request(review.prefix+'label','POST',data,{'Content-Type':'application/json'})[0],403)
            self.assertEqual(request(review.prefix+'label','POST',data,{'Content-Type':'application/json','Origin':'http://'+server.expected_host})[0],200)
        finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
