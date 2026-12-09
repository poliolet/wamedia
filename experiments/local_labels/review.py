"""Loopback-only human labeling sheet; no inference, uploads, or archive writes."""
import argparse
import fcntl
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit
from common import atomic, digest, label, read_manifest

class Review:
    def __init__(self, run):
        self.run = run.resolve()
        self.manifest = read_manifest(self.run)
        self.items = {i['id']: i for i in self.manifest['items']}
        self.token = secrets.token_urlsafe(32)
        self.prefix = '/s/' + self.token + '/'
        self.state = json.loads((self.run/'labels.json').read_text())
        # Immutable reference files, not the UI cache, are authoritative.
        for split in ('development', 'evaluation'):
            path = self.run/(split+'-frozen.json')
            if path.exists():
                frozen = json.loads(path.read_text())
                if frozen['manifest_sha256'] != digest(self.run/'manifest.json'):
                    raise ValueError('MANIFEST_CHANGED')
                self.state['labels'].update(frozen['labels'])
                self.state['frozen'][split] = True

    def save(self, data):
        if set(data) != {'id','label'} or data['id'] not in self.items:
            raise ValueError('INVALID_LABEL')
        item = self.items[data['id']]
        if self.state['frozen'].get(item['split']):
            raise ValueError('LABELS_FROZEN')
        value = label(data['label'])
        updated = dict(self.state, labels=dict(self.state['labels'], **{item['id']:value}))
        atomic(self.run/'labels.json', updated)
        self.state = updated

    def freeze(self, split):
        if split not in ('development','evaluation'):
            raise ValueError('INVALID_SPLIT')
        if self.state['frozen'].get(split):
            raise ValueError('ALREADY_FROZEN')
        ids = [i['id'] for i in self.items.values() if i['split']==split]
        if any(i not in self.state['labels'] for i in ids):
            raise ValueError('INCOMPLETE_LABELS')
        atomic(self.run/(split+'-frozen.json'), dict(manifest_sha256=digest(self.run/'manifest.json'),
               labels={i:self.state['labels'][i] for i in ids}))
        self.state['frozen'][split] = True
        atomic(self.run/'labels.json',self.state)

def handler(review):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass  # No URLs, filenames, tokens or label values in logs.

        def send(self, code, data, mime='application/json'):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'none'; img-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(data)

        def route(self):
            if self.headers.get('Host') != self.server.expected_host:
                return None
            path = urlsplit(self.path)
            if path.query or path.fragment or not path.path.startswith(review.prefix):
                return None
            return path.path[len(review.prefix):]

        def do_GET(self):
            route = self.route()
            if route in ('','app.js','style.css'):
                name = {'':'index.html','app.js':'app.js','style.css':'style.css'}[route]
                mime = {'':'text/html; charset=utf-8','app.js':'text/javascript; charset=utf-8','style.css':'text/css; charset=utf-8'}[route]
                return self.send(200,(Path(__file__).parent/'web'/name).read_bytes(),mime)
            if route == 'state':
                return self.send(200,dict(items=[dict(id=i['id'],split=i['split']) for i in review.items.values()], **review.state))
            if route and route.startswith('image/') and route[6:] in review.items:
                item = review.items[route[6:]]
                path = review.run/item['image']
                if path.is_symlink() or digest(path) != item['image_sha256']:
                    return self.send(409,dict(error='IMAGE_CHANGED'))
                return self.send(200,path.read_bytes(),'image/jpeg')
            return self.send(404,dict(error='NOT_FOUND'))

        def do_POST(self):
            route = self.route()
            if route not in ('label','freeze') or self.headers.get('Origin') != 'http://'+self.server.expected_host:
                return self.send(403,dict(error='FORBIDDEN'))
            if self.headers.get('Content-Type') != 'application/json' or self.headers.get('Transfer-Encoding'):
                return self.send(400,dict(error='INVALID_REQUEST'))
            try:
                length = int(self.headers.get('Content-Length','0'))
                if not 0 < length <= 4096:
                    raise ValueError('INVALID_REQUEST')
                data = json.loads(self.rfile.read(length))
                if route == 'label':review.save(data)
                elif set(data)=={'split'}:review.freeze(data['split'])
                else:raise ValueError('INVALID_REQUEST')
                return self.send(200,dict(saved=True))
            except (ValueError, KeyError, TypeError):
                return self.send(400,dict(error='Revisa els camps. Cal completar-los tots; les etiquetes fixades no es poden canviar.'))
    return Handler

def serve(run):
    os.umask(0o077)
    lock=(run/'review.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    review = Review(run)
    server = HTTPServer(('127.0.0.1',0),handler(review))
    server.timeout = 2
    server.expected_host = '127.0.0.1:'+str(server.server_port)
    atomic(run/'review-session.json', dict(url='http://'+server.expected_host+review.prefix, pid=os.getpid()))
    print('Local labeling sheet ready.',flush=True)
    try:server.serve_forever()
    finally:
        server.server_close()
        lock.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run',type=Path)
    serve(p.parse_args().run)
