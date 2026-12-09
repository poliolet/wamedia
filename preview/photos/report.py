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


def render(output):
    items=json.loads((output/'input.json').read_text())['items']
    result=json.loads((output/'result.json').read_text()) if (output/'result.json').exists() else json.loads((output/'progress.json').read_text())
    context=json.loads((output/'private-context.json').read_text())
    rows=review_rows(items,result)
    # All personal metadata is embedded as inert JSON. Dynamic text uses
    # textContent, never innerHTML; resource filenames cannot inject markup.
    data=json.dumps(dict(rows=rows,summary={k:v for k,v in result.items() if k!='matches'},
                         base=(Path(context['archive'])/'exports').as_uri()+'/'),ensure_ascii=True).replace('<',chr(92)+'u003c')
    html=r'''<!doctype html><html lang="ca"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'none'; connect-src 'none'; base-uri 'none'">
<title>Wamedia · Comparació amb Fotos</title><style>body{font:16px system-ui;margin:32px auto;padding:0 20px;max-width:1200px;color:#17212c}h1{font-size:28px}p{line-height:1.5}.note{background:#edf3f8;padding:16px;border-radius:8px}select,input,button{font:inherit;padding:8px;margin:4px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;vertical-align:top;padding:12px;border-bottom:1px solid #ddd;overflow-wrap:anywhere}td:first-child{max-width:260px}small{color:#456}#stats{font-weight:600}</style>
<h1>Comparació amb Fotos · només lectura</h1><p id="stats"></p><p id="scope"></p><p class="note">«Coincidència exacta» significa la mateixa mida i SHA-256 d’un recurs complet de Fotos. «Sense còpia exacta» significa que no s’ha trobat el mateix fitxer entre els recursos accessibles de Fotos comprovats en aquesta data; una versió editada o recomprimida pot existir. «Pendent de comprovar» inclou originals d’iCloud no llegits i cobertura incompleta. Altres biblioteques, contingut no sincronitzat o bloquejat queden fora d’aquesta comprovació. No s’ha importat, modificat ni esborrat cap element. Aquest informe no autoritza cap eliminació.</p>
<p class="note">«Per revisar» mostra tots els fitxers sense coincidència exacta trobada. Inclou pendents; no demostra que falten a Fotos. Una lectura acabada pot tindre cobertura incompleta.</p><details><summary>Abast i cobertura</summary><pre id="coverage"></pre></details>
<p><select id="filter"><option value="unmatched">Per revisar (sense coincidència)</option><option value="all">Tots</option><option value="exact">Coincidències exactes</option><option value="no_exact_match">Sense còpia exacta a Fotos</option><option value="not_confirmed">Pendents de comprovar</option></select><input id="search" placeholder="Cerca per fitxer o nom a Fotos" aria-label="Cerca"><button id="prev">Anterior</button><button id="next">Següent</button><span id="page"></span></p>
<table><thead><tr><th>Fitxer de l’arxiu</th><th>Tipus / mida</th><th>Resultat</th><th>Recursos coincidents a Fotos</th></tr></thead><tbody id="rows"></tbody></table>
<script type="application/json" id="data">DATA_PLACEHOLDER</script><script>
const data=JSON.parse(document.getElementById('data').textContent);let page=0;
const exact=data.rows.filter(r=>r.status==='exact').length;
const absent=data.rows.filter(r=>r.status==='no_exact_match').length;
document.getElementById('filter').value=data.rows.length>exact?'unmatched':'exact';
document.getElementById('stats').textContent=`${data.rows.length} fitxers · ${exact} coincidències exactes · ${absent} sense còpia exacta · ${data.rows.length-exact-absent} pendents de comprovar · estat: ${data.summary.state}`;
const outcomes=data.summary.resource_outcomes||{};
document.getElementById('scope').textContent=`Fotos: ${data.summary.assets_scanned||0} de ${data.summary.photos_assets||0} elements visibles revisats. ${outcomes.hashed||0} recursos llegits complets; ${outcomes.not_available_locally||0} no disponibles localment. ${data.summary.hidden_assets_included?'S’han inclòs els elements ocults accessibles.':'Aquest informe anterior no inclou elements ocults.'} ${data.summary.network_downloads_allowed?'Descàrregues d’iCloud autoritzades.':'Descàrregues d’iCloud desactivades.'} Data: ${data.summary.updated||'no disponible'}. Un element pot tindre diversos recursos (original, edició o Live Photo).`;
if(data.summary.unknown_resource)document.getElementById('scope').textContent+=' Hi ha elements sense cobertura de recursos suficient: les absències no s’han pogut demostrar.';
if(data.summary.library_change_observed)document.getElementById('scope').textContent+=' Fotos ha notificat canvis durant la lectura: aquest resultat correspon als recursos llegits durant el procés, no a una instantània atòmica de la fototeca.';
document.getElementById('coverage').textContent=JSON.stringify(data.summary,null,2);
function draw(){const f=document.getElementById('filter').value,q=document.getElementById('search').value.toLowerCase();const filtered=data.rows.filter(r=>(f==='all'||r.status===f||(f==='unmatched'&&r.status!=='exact'))&&JSON.stringify(r).toLowerCase().includes(q));const pages=Math.max(1,Math.ceil(filtered.length/100));page=Math.min(Math.max(0,page),pages-1);const body=document.getElementById('rows');body.replaceChildren();for(const r of filtered.slice(page*100,page*100+100)){const tr=document.createElement('tr');const td=document.createElement('td'),a=document.createElement('a');a.href=data.base+r.relative;a.textContent=r.relative.split('/').pop();td.append(a);tr.append(td);for(const text of [r.kind+' · '+(r.size/1048576).toFixed(2)+' MiB',r.status==='exact'?'Coincidència exacta':(r.status==='no_exact_match'?'Sense còpia exacta a Fotos':'Pendent de comprovar'),r.photos.map(p=>p.filename+' · '+p.asset_id+' · recurs '+p.resource_type).join('\n')]){const c=document.createElement('td');c.textContent=text;tr.append(c)}body.append(tr)}document.getElementById('page').textContent=`${page+1}/${pages} · ${filtered.length} resultats`}
for(const id of ['filter','search'])document.getElementById(id).oninput=()=>{page=0;draw()};document.getElementById('prev').onclick=()=>{page--;draw()};document.getElementById('next').onclick=()=>{page++;draw()};draw();
</script></html>'''.replace('DATA_PLACEHOLDER',data)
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
