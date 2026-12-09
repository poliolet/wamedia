from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
spec=importlib.util.spec_from_file_location('preservation',ROOT/'preview/preservation.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir='/private/tmp');self.root=Path(self.tmp.name).resolve()
        self.archive=self.root/'app/Jobs/batch-invented';self.archive.mkdir(parents=True)
        (self.archive/'.lock').touch();(self.archive/'exports/unknown-date').mkdir(parents=True)
        self.items=[]
        with closing(sqlite3.connect(self.archive/'catalog.sqlite')) as db:
            db.executescript('CREATE TABLE assets(id,sha256,size_bytes,media_type); CREATE TABLE copy_verifications(asset_id,relative_path,status,expected_sha256,reread_sha256,expected_size,reread_size);')
            for i,data in enumerate((b'INVENTED-A',b'INVENTED-BB')):
                h=hashlib.sha256(data).hexdigest();r='unknown-date/'+h+'.png';self.items.append(dict(relative=r,sha256=h,size=len(data),kind='png'))
                (self.archive/'exports'/r).write_bytes(data)
                db.execute('INSERT INTO assets VALUES (?,?,?,?)',(i,h,len(data),'png'))
                db.execute('INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?)',(i,r,'verified',h,h,len(data),len(data)))
            db.commit()
        self.before={str(f.relative_to(self.archive)):(f.read_bytes(),f.stat().st_mtime_ns) for f in self.archive.rglob('*') if f.is_file()}
        self.store=p.Store(self.archive,self.root/'app/Preservation');self.dest=self.root/'destination';self.dest.mkdir()
        with self.store.locked() as db:
            for item in self.items:self.store.choose(db,item['relative'],True)
    def tearDown(self):self.tmp.cleanup()
    def unchanged(self):
        self.assertEqual(self.before,{str(f.relative_to(self.archive)):(f.read_bytes(),f.stat().st_mtime_ns) for f in self.archive.rglob('*') if f.is_file()})
    def test_persistence_plan_dedup_copy_receipt_and_repeat(self):
        (self.dest/'other-name.png').write_bytes(b'INVENTED-A')
        store=p.Store(self.archive,self.root/'app/Preservation')
        with store.locked() as db:
            self.assertEqual(sum(i['keep'] for i in store.items(db)),2)
            plan=store.plan_folder(db,self.dest);self.assertEqual(plan['new_files'],1)
            self.assertEqual(len(list(self.dest.iterdir())),1)
            result=store.execute_folder(db,plan['id']);self.assertEqual((result['copied'],result['reused']),(1,1))
            self.assertEqual(store.execute_folder(db,plan['id'])['reused'],2)
            receipt=json.loads((store.plans/(plan['id']+'-receipt.json')).read_text());self.assertEqual(receipt['state'],'verified')
        self.unchanged()
    def test_modified_source_is_rejected(self):
        (self.archive/'exports'/self.items[0]['relative']).write_bytes(b'CORRUPTED')
        with self.store.locked() as db:
            with self.assertRaisesRegex(ValueError,'OUTPUT_DIGEST'):self.store.plan_folder(db,self.dest)
        self.assertEqual(list(self.dest.iterdir()),[])
    def test_symlink_and_overlap_rejected(self):
        (self.dest/'link').symlink_to(self.root/'app',target_is_directory=True)
        with self.store.locked() as db:
            with self.assertRaisesRegex(ValueError,'SCAN_INCOMPLETE'):self.store.plan_folder(db,self.dest)
            with self.assertRaisesRegex(ValueError,'OVERLAP'):self.store.plan_folder(db,self.archive)
        self.unchanged()
    def test_disappeared_reuse_never_becomes_unapproved_copy(self):
        original=self.dest/'exists.png';original.write_bytes(b'INVENTED-A')
        with self.store.locked() as db:
            plan=self.store.plan_folder(db,self.dest);original.unlink()
            with self.assertRaisesRegex(ValueError,'SAVE_PLAN_CHANGED'):self.store.execute_folder(db,plan['id'])
        self.assertEqual(list(self.dest.iterdir()),[]);self.unchanged()
    def test_interruption_keeps_verified_copy_then_reuses_it(self):
        def pause(stage,done,total):
            if stage=='saving_folder':raise KeyboardInterrupt
        with self.store.locked() as db:
            plan=self.store.plan_folder(db,self.dest)
            with self.assertRaises(KeyboardInterrupt):self.store.execute_folder(db,plan['id'],pause)
            receipt=json.loads((self.store.plans/(plan['id']+'-receipt.json')).read_text());self.assertEqual(receipt['verified'],1)
            result=self.store.execute_folder(db,plan['id']);self.assertEqual((result['copied'],result['reused']),(1,1))
        self.unchanged()
    def test_destination_conflict_not_overwritten(self):
        with self.store.locked() as db:
            plan=self.store.plan_folder(db,self.dest)
            fd=p.os.open(self.dest,p.os.O_RDONLY)
            with p.output_directory(self.dest,fd):pass
            p.os.close(fd)
            conflict=self.dest/'Wamedia'/Path(self.items[0]['relative']).name;conflict.write_bytes(b'FOREIGN')
            with self.assertRaisesRegex(ValueError,'DESTINATION_CONFLICT'):self.store.execute_folder(db,plan['id'])
            self.assertEqual(conflict.read_bytes(),b'FOREIGN')
        self.unchanged()
    def test_photo_preparation_reuses_journal_without_source_changes(self):
        with self.store.locked() as db:
            directory,count=self.store.photo_input(db);(directory/'journal.json').write_text('{"pending":true}')
            second,_=self.store.photo_input(db);self.assertEqual(directory,second)
            self.assertTrue(json.loads((second/'journal.json').read_text())['pending']);self.assertEqual(count,2)
        self.unchanged()

if __name__=='__main__':unittest.main()
