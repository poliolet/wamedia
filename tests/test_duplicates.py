"""Invented assets only: grouping is reversible and never deletes originals."""
import json
from pathlib import Path
import sqlite3
import uuid
import unittest
from contextlib import closing
from unittest.mock import patch
from test_preservation import PreservationTests, p
import duplicates as d


def feature(w=800,h=600,shift=0):
    rgb=[max(0,min(255,(i*17)%230+shift)) for i in range(768)]
    return dict(state='complete',version=d.VERSION,width=w,height=h,rgb=rgb,dhash='c6b98a5ce19a7321')


class DuplicateTests(PreservationTests):
    def propose(self,db):
        rows=self.store.items(db);members=[i['asset'] for i in rows]
        for n,i in enumerate(rows):db.execute('INSERT OR REPLACE INTO duplicate_features VALUES (?,?)',(i['asset'],json.dumps(feature(800*(n+1),600*(n+1)))))
        group=d.group_id(members);db.execute('INSERT INTO duplicate_groups VALUES (?,?,?,?)',(group,json.dumps(members),members[1],'proposed'));db.commit()
        return rows,group

    def test_confirm_preserves_raw_choices_and_selects_highest_resolution(self):
        with self.store.locked() as db:
            rows,g=self.propose(db)
            self.store.choose(db,rows[1]['relative'],False)
            original=db.execute('SELECT * FROM review ORDER BY asset').fetchall()
            self.assertEqual(len(self.store.selected(db,lambda *a:None)),1)
            d.confirm(db,g,True)
            self.assertEqual(db.execute('SELECT * FROM review ORDER BY asset').fetchall(),original)
            selected=self.store.selected(db,lambda *a:None)
            self.assertEqual([i['asset'] for i in selected],[rows[1]['asset']])
            plan=self.store.plan_folder(db,self.dest)
            self.assertEqual(len(plan['items']),1)
            result=self.store.execute_folder(db,plan['id']);self.assertEqual(result['verified'],1)
            self.assertEqual(next((self.dest/'Wamedia').glob('*.png')).read_bytes(),(self.archive/'exports'/rows[1]['relative']).read_bytes())
            d.confirm(db,g,False)
            self.assertEqual([i['asset'] for i in self.store.selected(db,lambda *a:None)],[rows[0]['asset']])
        self.unchanged()

    def test_manual_representative_survives_reload_scan_and_verified_save(self):
        with self.store.locked() as db:
            rows,g=self.propose(db)
            small,large=[r['asset'] for r in rows]
            self.store.start_review(db,[large,small],'invented')
            raw={t:db.execute('SELECT * FROM '+t).fetchall() for t in ('review','review_actions')}
            # First verify the old representative. Choosing another must not
            # overwrite its receipt or pretend that receipt covers new bytes.
            d.confirm(db,g,True)
            plan=self.store.plan_folder(db,self.dest);self.store.execute_folder(db,plan['id'])
            receipt=self.store.plans/(plan['id']+'-receipt.json');receipt_before=receipt.read_bytes()
            d.confirm(db,g,True,small)
            self.assertEqual(self.store.session(db)['queue'],[small])
            self.assertEqual(self.store.session(db)['cursor'],0)
            self.assertEqual(raw,{t:db.execute('SELECT * FROM '+t).fetchall() for t in raw})
            d.scan(self.store,db,lambda *a:None,lambda *a:self.fail('cached features expected'))
            self.assertEqual(d.records(db)[0]['representative'],small)
            self.assertEqual(receipt.read_bytes(),receipt_before)
        with self.store.locked() as db:
            self.assertEqual([r['asset'] for r in self.store.selected(db,lambda *a:None)],[small])
            folder,count=self.store.photo_input(db)
            self.assertEqual(count,1)
            self.assertEqual(json.loads((folder/'input.json').read_text())['items'][0]['asset'],small)
            plan=self.store.plan_folder(db,self.dest)
            self.assertEqual(plan['new_files'],1)
            self.assertEqual(self.store.execute_folder(db,plan['id'])['verified'],1)
            copied=self.dest/'Wamedia'/Path(rows[0]['relative']).name
            self.assertEqual(copied.read_bytes(),(self.archive/'exports'/rows[0]['relative']).read_bytes())
            self.assertEqual(receipt.read_bytes(),receipt_before)
            # Separation keeps the individual decisions, not a bulk rejection.
            d.confirm(db,g,False)
            self.assertEqual(raw,{t:db.execute('SELECT * FROM '+t).fetchall() for t in raw})
        self.unchanged()

    def test_invalid_manual_choice_or_failed_save_is_atomic(self):
        with self.store.locked() as db:
            rows,g=self.propose(db)
            self.store.start_review(db,[r['asset'] for r in rows],'invented')
            groups=d.records(db);session=self.store.session(db)
            for choice in ('outside',{},[],42):
                with self.assertRaisesRegex(ValueError,'INVALID_DUPLICATE_REPRESENTATIVE'):d.confirm(db,g,True,choice)
                self.assertEqual(d.records(db),groups)
                self.assertEqual(self.store.session(db),session)
            with self.assertRaisesRegex(ValueError,'INVALID_DUPLICATE_REPRESENTATIVE'):d.confirm(db,g,False,rows[0]['asset'])
            db.execute("CREATE TRIGGER fail_queue BEFORE UPDATE ON review_session BEGIN SELECT RAISE(ABORT,'INVENTED_FAILURE'); END")
            db.commit()
            with self.assertRaises(sqlite3.IntegrityError):d.confirm(db,g,True,rows[0]['asset'])
            self.assertEqual(d.records(db),groups)
            self.assertEqual(self.store.session(db),session)
        self.unchanged()

    def test_manual_choice_does_not_resolve_retention_conflict(self):
        with self.store.locked() as db:
            rows,g=self.propose(db)
            self.store.review_action(db,dict(action='decide',asset=rows[1]['asset'],decision='reject',id=str(uuid.uuid4())))
            d.confirm(db,g,True,rows[0]['asset'])
            with self.assertRaisesRegex(ValueError,'DUPLICATE_DECISION_CONFLICT'):self.store.selected(db,lambda *a:None)
        self.unchanged()

    def test_conflict_requires_review_and_group_undo_restores_raw_marks(self):
        with self.store.locked() as db:
            rows,g=self.propose(db)
            self.store.review_action(db,dict(action='decide',asset=rows[1]['asset'],decision='reject',id=str(uuid.uuid4())))
            d.confirm(db,g,True)
            self.assertTrue(all(i['duplicate']['conflict'] for i in self.store.items(db)))
            with self.assertRaisesRegex(ValueError,'DUPLICATE_DECISION_CONFLICT'):self.store.selected(db,lambda *a:None)
            queue=self.store.start_review(db,[i['asset'] for i in rows],'invented')['queue']
            self.assertEqual(queue,[rows[1]['asset']])
            action=dict(action='decide',asset=queue[0],decision='keep',advance=True,id=str(uuid.uuid4()))
            self.assertEqual(self.store.review_action(db,action)['cursor'],1)
            self.assertEqual(self.store.review_action(db,action)['cursor'],1)
            self.assertEqual(len(self.store.selected(db,lambda *a:None)),1)
        with self.store.locked() as db:
            self.store.undo_review(db)
            self.assertEqual(self.store.session(db)['cursor'],0)
            self.assertEqual([i['individual_decision'] for i in self.store.items(db)],['keep','reject'])
        self.unchanged()

    def test_low_resolution_photos_receipt_does_not_cover_best(self):
        with self.store.locked() as db:
            rows,g=self.propose(db);d.confirm(db,g,True)
            photo=p.private(self.store.directory/'photos')
            p.atomic_json(photo/'journal.json',{str(rows[0]['size'])+':'+rows[0]['sha256']:dict(state='verified_import')})
            self.assertEqual(self.store.selected(db,lambda *a:None,photos_pending=True)[0]['asset'],rows[1]['asset'])
        self.unchanged()

    def test_scan_resumes_and_preserves_groups_and_decisions(self):
        calls=[]
        def extract(archive,item):calls.append(item['sha256']);return feature(800*(len(calls)),600*(len(calls)))
        with self.store.locked() as db:
            before=db.execute('SELECT * FROM review').fetchall()
            summary=d.scan(self.store,db,lambda *a:None,extract)
            self.assertEqual(summary['proposed'],1)
            self.assertEqual(db.execute('SELECT * FROM review').fetchall(),before)
            self.assertEqual(len(self.store.selected(db,lambda *a:None)),2)
            g=d.records(db)[0];d.confirm(db,g['id'],True)
            d.scan(self.store,db,lambda *a:None,extract)
            self.assertEqual(len(calls),2);self.assertEqual(d.records(db)[0]['state'],'confirmed')
        self.unchanged()

    def test_interrupted_scan_reuses_checkpoint_without_changing_decisions(self):
        calls=[]
        def extract(archive,item):
            calls.append(item['asset'])
            if len(calls)==2:raise KeyboardInterrupt
            return feature()
        with self.store.locked() as db:
            before=db.execute('SELECT * FROM review').fetchall()
            with self.assertRaises(KeyboardInterrupt):d.scan(self.store,db,lambda *a:None,extract)
            self.assertEqual(db.execute('SELECT count(*) FROM duplicate_features').fetchone()[0],1)
            resumed=[]
            def resume(archive,item):resumed.append(item['asset']);return feature(1600,1200)
            self.assertEqual(d.scan(self.store,db,lambda *a:None,resume)['proposed'],1)
            self.assertEqual(len(resumed),1)
            self.assertEqual(before,db.execute('SELECT * FROM review').fetchall())
        self.unchanged()

    def test_migration_v1_copies_choices_session_and_history(self):
        with self.store.locked() as db:
            rows=self.store.items(db);self.store.start_review(db,[r['asset'] for r in rows],'saved')
            before={table:db.execute('SELECT * FROM '+table).fetchall() for table in ('review','review_session','review_actions')}
            # Simulate the prior schema using a fresh backup filename.
            (self.store.directory/'choices-before-duplicates-v2.sqlite').unlink()
            db.execute('PRAGMA user_version=1');db.commit()
        with self.store.locked() as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],2)
            self.assertEqual(before,{table:db.execute('SELECT * FROM '+table).fetchall() for table in before})
        with closing(sqlite3.connect(self.store.directory/'choices-before-duplicates-v2.sqlite')) as backup:
            self.assertEqual(backup.execute('PRAGMA user_version').fetchone()[0],1)
            self.assertEqual(backup.execute('SELECT * FROM review_session').fetchall(),before['review_session'])
        self.unchanged()

    def test_ranking_candidates_and_avoid_chains(self):
        features={'a':feature(),'b':feature(1600,1200,2),'c':feature(3200,2400,4)}
        self.assertEqual(d.best(list(features),features),'c')
        groups,_=d.candidates(features);self.assertEqual(len(groups),1)
        self.assertFalse(d.similar(feature(),feature(800,800)))
        f=feature();f['rgb']=[5]*768;self.assertFalse(d.similar(f,f))
        f['rgb']=[255,0,0]*256;self.assertFalse(d.similar(f,f))
        f=feature();f['rgb']=[255-x for x in f['rgb']];self.assertFalse(d.similar(feature(),f))
        # Edges of a similarity chain cannot silently form one group.
        features={'a':feature(800,600,0),'b':feature(800,600,5),'c':feature(800,600,10)}
        groups,_=d.candidates(features);self.assertTrue(all(len(g)<=2 for g in groups))

    def test_failed_group_decision_is_atomic(self):
        with self.store.locked() as db:
            rows,g=self.propose(db);d.confirm(db,g,True)
            queue=self.store.start_review(db,[r['asset'] for r in rows],'saved')['queue']
            db.execute('PRAGMA query_only=ON')
            with self.assertRaises(sqlite3.OperationalError):self.store.review_action(db,dict(id=str(uuid.uuid4()),action='decide',asset=queue[0],decision='reject',advance=True))
            self.assertEqual(self.store.session(db)['cursor'],0)
            self.assertTrue(all(i['individual_decision']=='keep' for i in self.store.items(db)))
        self.unchanged()


class MergeGroupsTests(unittest.TestCase):
    def fixture(self):
        db=sqlite3.connect(':memory:');d.schema(db)
        db.execute('CREATE TABLE review_session(id PRIMARY KEY,queue,cursor,source)')
        db.execute('CREATE TABLE review(asset PRIMARY KEY,decision)')
        rows=[]
        for n,a in enumerate('abcdx',1):
            db.execute('INSERT INTO duplicate_features VALUES (?,?)',(a,json.dumps(feature(400*n,300*n))))
            db.execute('INSERT INTO review VALUES (?,?)',(a,'keep' if a=='a' else 'pending'))
            rows.append(dict(asset=a,relative=a+'.jpg',kind='jpg',decision='keep' if a=='a' else 'pending',keep=a=='a'))
        for name,members in [('left',['a','b']),('right',['c','d'])]:
            db.execute('INSERT INTO duplicate_groups VALUES (?,?,?,?)',(name,json.dumps(members),members[-1],'confirmed'))
        db.execute('INSERT INTO review_session VALUES (1,?,1,?)',(json.dumps(['x','b','x','d','c']),'invented'))
        db.commit();return db,rows

    def test_explicit_merge_keeps_choices_and_prefix_and_uses_best(self):
        db,rows=self.fixture()
        with closing(db):
            before=db.execute('SELECT * FROM review').fetchall()
            merged=d.merge(db,['left','right'],rows)
            self.assertEqual(d.records(db),[dict(id=merged,members=list('abcd'),representative='d',state='confirmed')])
            self.assertEqual(before,db.execute('SELECT * FROM review').fetchall())
            queue,cursor=db.execute('SELECT queue,cursor FROM review_session').fetchone()
            self.assertEqual((json.loads(queue),cursor),(['x','d','x'],1))
            decorated=d.decorate(db,rows)
            self.assertEqual([r['asset'] for r in decorated if r.get('keep')],['d'])
            # Separating retains raw choices, without pretending to undo later decisions.
            d.confirm(db,merged,False)
            self.assertEqual(before,db.execute('SELECT * FROM review').fetchall())

    def test_merge_conflicting_marks_remain_conflict_not_overwritten(self):
        db,rows=self.fixture()
        with closing(db):
            rows[2]['decision']='reject';d.merge(db,['left','right'],rows)
            marked=d.decorate(db,rows)
            self.assertTrue(all(r['duplicate']['conflict'] for r in marked if r['asset']!='x'))
            self.assertFalse(any(r['keep'] for r in marked))

    def test_invalid_stale_and_missing_features_leave_groups_unchanged(self):
        db,rows=self.fixture()
        with closing(db):
            original=d.records(db)
            for ids in (None,[],['left'],['left','left'],['left',{}],['left','gone']):
                with self.assertRaises(ValueError):d.merge(db,ids,rows)
                self.assertEqual(original,d.records(db))
            db.execute('DELETE FROM duplicate_features WHERE asset=?',('d',));db.commit()
            with self.assertRaisesRegex(ValueError,'DUPLICATE_MERGE_CHANGED'):d.merge(db,['left','right'],rows)
            self.assertEqual(original,d.records(db))

    def test_merge_transaction_failure_restores_old_groups_and_session(self):
        db,rows=self.fixture()
        with closing(db):
            original=d.records(db);session=db.execute('SELECT * FROM review_session').fetchall()
            # Failure after delete+insert, during the queue update, must roll back all changes.
            db.execute("CREATE TRIGGER fail_queue BEFORE UPDATE ON review_session BEGIN SELECT RAISE(ABORT,'INVENTED_FAILURE'); END")
            db.commit()
            with self.assertRaises(sqlite3.IntegrityError):d.merge(db,['left','right'],rows)
            self.assertEqual(original,d.records(db));self.assertEqual(session,db.execute('SELECT * FROM review_session').fetchall())

    def test_merge_refuses_oversized_response_and_external_overlap(self):
        db,rows=self.fixture()
        with closing(db):
            original=d.records(db);rows[0]['relative']='x'*41000
            with self.assertRaisesRegex(ValueError,'DUPLICATE_MERGE_LIMIT'):d.merge(db,['left','right'],rows)
            self.assertEqual(original,d.records(db));rows[0]['relative']='a.jpg'
            db.execute('INSERT INTO duplicate_groups VALUES (?,?,?,?)',('overlap',json.dumps(['d','x']),'x','confirmed'));db.commit()
            with self.assertRaisesRegex(ValueError,'DUPLICATE_GROUP_OVERLAP'):d.merge(db,['left','right'],rows)

    def test_human_confirmation_can_join_a_conservatively_split_chain(self):
        # Reproduces fragmentation without loosening the automatic identity boundary.
        features={a:feature(400*(i+1),300*(i+1),shift) for i,(a,shift) in enumerate(zip('abcd',[0,0,9,9]))}
        groups,_=d.candidates(features);self.assertEqual(groups,[['a','b'],['c','d']])
        self.assertFalse(d.similar(features['a'],features['c']))
        db,rows=self.fixture()
        with closing(db):
            for a,f in features.items():db.execute('UPDATE duplicate_features SET payload=? WHERE asset=?',(json.dumps(f),a))
            db.commit();gid=d.merge(db,['left','right'],rows)
            self.assertEqual(d.records(db)[0]['representative'],'d')
            self.assertEqual(gid,d.group_id(list('abcd')))

    def test_manual_merge_choice_is_explicit_and_validated(self):
        db,rows=self.fixture()
        with closing(db):
            original=d.records(db)
            with self.assertRaisesRegex(ValueError,'INVALID_DUPLICATE_REPRESENTATIVE'):d.merge(db,['left','right'],rows,'x')
            self.assertEqual(d.records(db),original)
            d.merge(db,['left','right'],rows,'a')
            self.assertEqual(d.records(db)[0]['representative'],'a')
            self.assertEqual([i['asset'] for i in d.decorate(db,rows) if i['keep']],['a'])

    def test_dispatch_requires_confirmation_for_manual_representative(self):
        store=unittest.mock.MagicMock();db,rows=self.fixture()
        store.locked.return_value.__enter__.return_value=db
        with closing(db),patch.object(p,'Store',return_value=store),patch.object(d,'confirm') as confirm:
            with self.assertRaisesRegex(ValueError,'DUPLICATE_GROUP_CONFIRMATION_REQUIRED'):
                p.dispatch(dict(operation='preservation_duplicates_confirm',group='left',enabled=True,representative='a'),None,None,lambda *a,**k:None)
            confirm.assert_not_called()
            p.dispatch(dict(operation='preservation_duplicates_confirm',group='left',enabled=True,representative='a',confirm=True),None,None,lambda *a,**k:None)
            confirm.assert_called_once_with(db,'left',True,'a')

    def test_dispatch_requires_confirmation_before_merge(self):
        # Authorization is checked before invoking the grouping mutation.
        store=unittest.mock.MagicMock();db,rows=self.fixture()
        store.locked.return_value.__enter__.return_value=db
        with closing(db),patch.object(p,'Store',return_value=store),patch.object(d,'merge') as merge:
            with self.assertRaisesRegex(ValueError,'DUPLICATE_GROUP_CONFIRMATION_REQUIRED'):
                p.dispatch(dict(operation='preservation_duplicates_merge',groups=['left','right']),None,None,lambda *a,**k:None)
            merge.assert_not_called()
