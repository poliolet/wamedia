import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('photos_report',ROOT/'preview/photos/report.py')
report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report)


class PhotosComparisonTests(unittest.TestCase):
    def coverage(self, **changes):
        result=dict(coverage_version=1,state='completed',authorization='authorized',
                    library_change_observed=False,unknown_resource=False,library_mutations_requested=False,
                    hidden_assets_included=True,scope='accessible_PhotoKit_image_video_resources_only',
                    comparison='complete_resource_sha256_and_size',assets_scanned=4,photos_assets=4,
                    covered_sizes=[3,8],unresolved_sizes=[],matches={})
        result.update(changes);return result

    def test_complete_coverage_classifies_photo_and_video_without_exact_copy(self):
        items=[dict(relative='invented.'+kind,size=size,sha256='a'*64,kind=kind) for kind,size in [('jpg',3),('mp4',8),('gif',12)]]
        self.assertEqual([r['status'] for r in report.review_rows(items,self.coverage())],['no_exact_match','no_exact_match','not_confirmed'])
        self.assertEqual(report.covered_sizes(self.coverage(unresolved_sizes=[8])),{3})

    def test_incomplete_or_malformed_proof_never_means_absent(self):
        for change in [dict(state='cancelled'),dict(authorization='limited'),dict(library_change_observed=True),
                       dict(unknown_resource=True),dict(library_mutations_requested=True),dict(hidden_assets_included=False),
                       dict(assets_scanned=3),dict(assets_scanned=True),dict(photos_assets=-1),dict(coverage_version=True),
                       dict(coverage_version=2),dict(covered_sizes=[True]),dict(covered_sizes=None),dict(unresolved_sizes=None),
                       dict(scope='global_account'),dict(comparison='thumbnail_hash')]:
            with self.subTest(change=change):self.assertEqual(report.covered_sizes(self.coverage(**change)),set())
        complete=self.coverage()
        for key in complete:
            if key=='matches':continue
            incomplete=dict(complete);incomplete.pop(key)
            with self.subTest(missing=key):self.assertEqual(report.covered_sizes(incomplete),set())
        self.assertEqual(report.covered_sizes(dict(state='completed',matches={})),set())

    def test_positive_evidence_survives_incomplete_scan(self):
        item=dict(relative='invented.mp4',size=8,sha256='b'*64,kind='mp4')
        result=self.coverage(state='cancelled',matches={'8:'+('b'*64):[dict(filename='invented.mp4')]})
        self.assertEqual(report.review_rows([item],result)[0]['status'],'exact')

    def test_matching_requires_size_and_hash(self):
        items=[dict(relative='invented',size=3,sha256='a'*64,kind='png')]
        for key,expected in [('3:'+('a'*64),'exact'),('4:'+('a'*64),'not_confirmed'),('3:'+('b'*64),'not_confirmed')]:
            self.assertEqual(report.review_rows(items,dict(matches={key:[dict(filename='invented')]}))[0]['status'],expected)
        self.assertEqual(report.review_rows(items,dict(state='blocked'))[0]['status'],'not_confirmed')

    def test_report_escapes_untrusted_names_and_has_valid_javascript(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);digest='a'*64;trap='</script><script>alert(1)</script>'
            (root/'input.json').write_text(json.dumps(dict(items=[dict(relative='unknown-date/'+digest+'.png',size=3,sha256=digest,kind='png')])))
            (root/'private-context.json').write_text(json.dumps(dict(archive=str(root/'archive'))))
            (root/'result.json').write_text(json.dumps(dict(state='completed',matches={'3:'+digest:[dict(filename=trap,asset_id='invented',resource_type=1)]})))
            result=report.render(root);self.assertEqual(result['exact_matches'],1)
            text=(root/'review.html').read_text();self.assertNotIn(trap,text)
            embedded=re.search(r'<script type="application/json" id="data">(.*?)</script>',text,re.S).group(1)
            self.assertEqual(json.loads(embedded)['rows'][0]['photos'][0]['filename'],trap)
            script=re.findall(r'<script>(.*?)</script>',text,re.S)[0]
            js=root/'script.js';js.write_text(script)
            subprocess.run(['/opt/homebrew/bin/node','--check',str(js)],check=True,capture_output=True)

    def test_prepare_verifies_bytes_and_preserves_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();archive=root/'archive';archive.mkdir()
            (archive/'.lock').touch();exports=archive/'exports/unknown-date';exports.mkdir(parents=True)
            payload=b'INVENTED';digest=hashlib.sha256(payload).hexdigest();relative='unknown-date/'+digest+'.png'
            media=archive/'exports'/relative;media.write_bytes(payload)
            catalog=archive/'catalog.sqlite'
            with sqlite3.connect(catalog) as db:
                db.executescript('CREATE TABLE assets(id,sha256,size_bytes,media_type); CREATE TABLE copy_verifications(asset_id,relative_path,status,expected_sha256,reread_sha256,expected_size,reread_size);')
                db.execute('INSERT INTO assets VALUES (1,?,?,?)',(digest,len(payload),'png'))
                db.execute('INSERT INTO copy_verifications VALUES (1,?,?,?,?,?,?)',(relative,'verified',digest,digest,len(payload),len(payload)))
            before=catalog.read_bytes();st=media.stat()
            self.assertEqual(report.prepare(archive,root/'result')['archive_files_verified'],1)
            self.assertEqual(catalog.read_bytes(),before);self.assertEqual(media.stat().st_mtime_ns,st.st_mtime_ns)
            media.write_bytes(b'CHANGED!')
            with self.assertRaisesRegex(ValueError,'OUTPUT_DIGEST'):report.prepare(archive,root/'bad')
            self.assertFalse((root/'bad').exists())


if __name__=='__main__':unittest.main()
