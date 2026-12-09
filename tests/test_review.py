"""Invented review fixtures; never opens user storage."""
import json
import sqlite3
import uuid
from test_preservation import PreservationTests, p

class ReviewTests(PreservationTests):
    def action(self,db,**kw):
        return self.store.review_action(db,dict(id=str(uuid.uuid4()),**kw))
    def test_atomic_cursor_replay_and_reopen(self):
        with self.store.locked() as db:
            items=self.store.items(db);queue=[i['asset'] for i in items]
            self.store.start_review(db,queue,'invented filter')
            request=dict(id=str(uuid.uuid4()),action='decide',asset=queue[0],decision='doubt',advance=True)
            self.store.review_action(db,request)
        with self.store.locked() as db:
            self.assertEqual(self.store.review_action(db,request)['cursor'],1)
            self.assertEqual(self.store.items(db)[0]['decision'],'doubt')
            self.store.undo_review(db)
            self.assertEqual(self.store.session(db)['cursor'],0)
            self.assertEqual(self.store.items(db)[0]['decision'],'keep')
        self.unchanged()
    def test_range_preserves_keep_and_durable_undo(self):
        with self.store.locked() as db:
            items=self.store.items(db);queue=[i['asset'] for i in items]
            self.action(db,action='decide',asset=queue[1],decision='pending')
            self.store.start_review(db,queue,'frozen order')
            self.action(db,action='range',end=1,confirm=True)
            self.assertEqual([i['decision'] for i in self.store.items(db)],['keep','reject'])
        with self.store.locked() as db:
            self.store.undo_review(db)
            self.assertEqual([i['decision'] for i in self.store.items(db)],['keep','pending'])
            self.assertEqual(self.store.session(db)['queue'],queue)
        self.unchanged()
    def test_failed_write_never_advances(self):
        with self.store.locked() as db:
            queue=[i['asset'] for i in self.store.items(db)];self.store.start_review(db,queue,'test')
            db.execute('PRAGMA query_only=ON')
            with self.assertRaises(sqlite3.OperationalError):self.action(db,action='decide',asset=queue[0],decision='reject',advance=True)
            self.assertEqual(self.store.session(db)['cursor'],0)
            self.assertEqual(self.store.items(db)[0]['decision'],'keep')
    def test_legacy_upgrade_backup_restore_and_old_writer_blocked(self):
        # A separate invented legacy database, including an explicit old unmark.
        directory=self.root/'legacy';directory.mkdir(mode=0o700)
        store=p.Store(self.archive,directory)
        with sqlite3.connect(store.database) as db:
            db.execute('CREATE TABLE choices(relative TEXT PRIMARY KEY,keep INTEGER,updated TEXT)')
            for i,item in enumerate(self.items):db.execute('INSERT INTO choices VALUES (?,?,?)',(item['relative'],int(i==0),'before'))
        with store.locked() as db:
            self.assertEqual(sorted(i['decision'] for i in store.items(db)),['keep','pending'])
            with self.assertRaisesRegex(sqlite3.IntegrityError,'REVIEW_UPGRADE_REQUIRED'):db.execute("UPDATE choices SET keep=0")
        with sqlite3.connect(store.directory/'choices-before-review-v1.sqlite') as backup, sqlite3.connect(self.root/'restored.sqlite') as restored:
            backup.backup(restored)
            self.assertEqual(restored.execute('SELECT sum(keep),count(*) FROM choices').fetchone(),(1,2))
            self.assertEqual(restored.execute('PRAGMA user_version').fetchone()[0],0)
        self.unchanged()
    def test_bad_cursor_range_and_queue_are_rejected(self):
        with self.store.locked() as db:
            queue=[i['asset'] for i in self.store.items(db)]
            with self.assertRaisesRegex(ValueError,'QUEUE'):self.store.start_review(db,queue+queue,'test')
            self.store.start_review(db,queue,'test')
            with self.assertRaisesRegex(ValueError,'CURSOR_CHANGED'):self.action(db,action='decide',asset=queue[1],decision='reject',advance=True)
            with self.assertRaisesRegex(ValueError,'RANGE'):self.action(db,action='range',end=1,confirm=False)
            self.assertEqual(self.store.session(db)['cursor'],0)

    def test_photos_receipt_is_separate_from_decision_and_folder(self):
        with self.store.locked() as db:
            rows=self.store.items(db);item=rows[0]
            directory,_=self.store.photo_input(db)
            p.atomic_json(directory/'journal.json',{str(item['size'])+':'+item['sha256']:dict(state='verified_import',verified_at='invented-date')})
            _,count=self.store.photo_input(db,pending_only=True);self.assertEqual(count,1)
            self.assertEqual(len(self.store.selected(db,lambda *a:None)),2)
            self.action(db,action='decide',asset=item['asset'],decision='reject')
            self.assertEqual(self.store.items(db)[0]['photos_receipt_state'],'verified_import')
            self.store.undo_review(db)
            self.assertEqual(self.store.items(db)[0]['decision'],'keep')
        self.unchanged()

    def test_unicode_ai_reason_frames_stay_bounded(self):
        directory=p.private(self.store.directory/'ai')
        with self.store.locked() as db:items=self.store.items(db)
        p.atomic_json(directory/'results.json',{i['asset']:dict(state='complete',prediction=dict(meme='yes',types=['photo'],language='other',reason='😀'*500)) for i in items})
        events=[]
        p.dispatch(dict(operation='preservation_load'),self.archive,self.root/'app/Preservation',lambda kind,**data:events.append(dict(type=kind,data=data)))
        self.assertTrue(all(len(json.dumps(event).encode())<65536 for event in events))
        self.unchanged()
