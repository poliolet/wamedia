"""Prepare and render private exact-match comparisons; no Photos mutation."""
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys


def prepare(archive,output,progress=lambda done,total:None):
    if archive.resolve()!=archive or any(p.is_symlink() for p in (archive,*archive.parents)):
        raise ValueError('UNSAFE_ARCHIVE')
    fd=os.open(archive/'.lock',os.O_RDONLY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        catalog=archive/'catalog.sqlite';before=hashlib.sha256(catalog.read_bytes()).digest()
        with closing(sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
            if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('CATALOG_INTEGRITY')
            rows=db.execute('''SELECT a.sha256,a.size_bytes,a.media_type,v.relative_path
                FROM assets a JOIN copy_verifications v ON a.id=v.asset_id
                WHERE v.status='verified' AND a.sha256=v.expected_sha256 AND a.sha256=v.reread_sha256
                AND a.size_bytes=v.expected_size AND a.size_bytes=v.reread_size ORDER BY v.relative_path''').fetchall()
            if not rows or len(rows)!=db.execute('SELECT count(*) FROM assets').fetchone()[0]:raise ValueError('INCOMPLETE_VERIFICATION')
        items=[]
        for digest,size,kind,relative in rows:
            if not re.fullmatch(r'unknown-date/[0-9a-f]{64}\.(png|jpg|gif|webp|heic|avif|mov|mp4)',relative):raise ValueError('UNSAFE_OUTPUT')
            path=archive/'exports'/relative
            if path.resolve()!=path or any(p.is_symlink() for p in (path,*path.parents)):raise ValueError('UNSAFE_OUTPUT')
            with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
                st=os.fstat(f.fileno());h=hashlib.sha256()
                if not stat.S_ISREG(st.st_mode) or st.st_size!=size:raise ValueError('OUTPUT_SIZE')
                for block in iter(lambda:f.read(1024**2),b''):h.update(block)
                after=os.fstat(f.fileno())
                if (st.st_ino,st.st_size,st.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('OUTPUT_CHANGED')
            if h.hexdigest()!=digest:raise ValueError('OUTPUT_DIGEST')
            items.append(dict(relative=relative,sha256=digest,size=size,kind=kind))
            if len(items)%100==0 or len(items)==len(rows):progress(len(items),len(rows))
        if hashlib.sha256(catalog.read_bytes()).digest()!=before:raise ValueError('CATALOG_CHANGED')
        output.mkdir(mode=0o700,parents=True,exist_ok=False)
        (output/'input.json').write_text(json.dumps(dict(items=items)))
        (output/'private-context.json').write_text(json.dumps(dict(archive=str(archive),catalog_sha256=before.hex())))
        return dict(archive_files_verified=len(items))
    finally:os.close(fd)


def covered_sizes(result):
    """Accept negative evidence only from a complete, stable, versioned scan.

    Historical reports and malformed coverage remain unknown. This covers
    accessible PhotoKit resources at scan time, never the entire iCloud account.
    """
    if not (type(result.get('coverage_version')) is int and result['coverage_version']==1
            and result.get('state')=='completed' and result.get('authorization')=='authorized'
            and result.get('library_change_observed') is False and result.get('unknown_resource') is False
            and result.get('library_mutations_requested') is False and result.get('hidden_assets_included') is True
            and result.get('scope')=='accessible_PhotoKit_image_video_resources_only'
            and result.get('comparison')=='complete_resource_sha256_and_size'):
        return set()
    scanned,total=result.get('assets_scanned'),result.get('photos_assets')
    if type(scanned) is not int or type(total) is not int or scanned<0 or scanned!=total:
        return set()
    covered,unresolved=result.get('covered_sizes'),result.get('unresolved_sizes')
    if not all(isinstance(v,list) and all(type(n) is int and n>=0 for n in v) for v in (covered,unresolved)):
        return set()
    return set(covered)-set(unresolved)


def review_rows(items,result):
    matches=result.get('matches',{});covered=covered_sizes(result)
    return [dict(relative=i['relative'],kind=i['kind'],size=i['size'],
                 status=('exact' if matches.get(str(i['size'])+':'+i['sha256']) else
                         'no_exact_match' if i['size'] in covered else 'not_confirmed'),
                 photos=matches.get(str(i['size'])+':'+i['sha256'],[])) for i in items]


def render_html(rows,summary,base,language='ca'):
    if language not in ('ca','es','en'):raise ValueError('INVALID_LANGUAGE')
    root=Path(__file__).resolve().parent
    catalog=root/'catalog.json'
    if not catalog.exists():catalog=root.parents[1]/'macos/Localization/catalog.json'
    translations=json.loads(catalog.read_text())
    def inert(value):return json.dumps(value,ensure_ascii=True).replace('<',chr(92)+'u003c')
    template=(root/'report.html').read_text()
    return template.replace('TRANSLATIONS_PLACEHOLDER',inert(translations)).replace('DATA_PLACEHOLDER',inert(dict(rows=rows,summary=summary,base=base,language=language)))


def render(output,language='ca'):
    items=json.loads((output/'input.json').read_text())['items']
    result=json.loads((output/'result.json').read_text()) if (output/'result.json').exists() else json.loads((output/'progress.json').read_text())
    context=json.loads((output/'private-context.json').read_text())
    rows=review_rows(items,result)
    # All personal metadata is embedded as inert JSON. Dynamic text uses
    # textContent, never innerHTML; resource filenames cannot inject markup.
    html=render_html(rows,{k:v for k,v in result.items() if k!='matches'},(Path(context['archive'])/'exports').as_uri()+'/',language)
    (output/'review.html').write_text(html)
    (output/'review.json').write_text(json.dumps(dict(summary={k:v for k,v in result.items() if k!='matches'},files=rows),indent=2))
    return dict(state=result['state'],archive_files=len(rows),exact_matches=sum(r['status']=='exact' for r in rows),no_exact_match=sum(r['status']=='no_exact_match' for r in rows),not_confirmed=sum(r['status']=='not_confirmed' for r in rows))


if __name__=='__main__':
    os.umask(0o077)
    try:
        if sys.argv[1]=='prepare':result=prepare(Path(sys.argv[2]),Path(sys.argv[3]))
        elif sys.argv[1]=='render':result=render(Path(sys.argv[2]))
        else:raise ValueError('INVALID_OPERATION')
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps(dict(state='failed',code=type(e).__name__)));raise SystemExit(1)
