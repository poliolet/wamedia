"""Pinned, offline assembly of a relocatable CPython runtime for local candidates.

Network access is only available through the explicit download subcommand.
No package installer, user site, build-host environment or personal data is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MACHO = {b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'}


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def specifications():
    python = json.loads((ROOT / 'locks/macos-portable-python.json').read_text())
    wheels = json.loads((ROOT / 'locks/macos-preview-dependencies.json').read_text())['wheels']
    return python, wheels


def checked_input(folder, spec):
    path = folder / spec['filename']
    if path.is_symlink() or not path.is_file() or digest(path) != spec['sha256']:
        raise ValueError('PORTABLE_INPUT_HASH_MISMATCH')
    return path


def download(folder):
    folder.mkdir(parents=True, exist_ok=True)
    python, wheels = specifications()
    for spec in [python['install'], python['notices'], *wheels]:
        target = folder / spec['filename']
        if target.exists():
            checked_input(folder, spec)
            continue
        with tempfile.TemporaryDirectory(prefix='.download-',dir=folder) as temp:
            partial=Path(temp)/'artifact'
            subprocess.run(['/usr/bin/curl', '--proto', '=https', '--proto-redir', '=https',
                            '--fail', '--location', '--silent', '--show-error', spec['url'], '-o', str(partial)], check=True)
            if digest(partial) != spec['sha256']:
                raise ValueError('PORTABLE_DOWNLOAD_HASH_MISMATCH')
            # Refuse a concurrent/pre-existing destination instead of replacing it.
            os.link(partial,target)



def safe_member(name):
    path = PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or '\\' in name:
        raise ValueError('UNSAFE_RUNTIME_ARCHIVE')
    return path


def install(resources, inputs):
    """Use only immutable pinned archives; reject platform mismatch before copying."""
    python, wheels = specifications()
    if platform.system() != 'Darwin' or platform.machine() != python['architecture']:
        raise ValueError('PORTABLE_ARCHITECTURE_UNSUPPORTED')
    install_archive = checked_input(inputs, python['install'])
    notices_archive = checked_input(inputs, python['notices'])
    wheel_paths = [checked_input(inputs, w) for w in wheels]
    with tarfile.open(install_archive) as archive:
        for member in archive.getmembers():
            path = safe_member(member.name)
            if not path.parts or path.parts[0] != 'python':
                raise ValueError('UNSAFE_RUNTIME_ARCHIVE')
        archive.extractall(resources, filter='data')
    home = resources / 'python'
    for p in home.rglob('*'):
        if p.is_symlink() and not p.resolve().is_relative_to(home.resolve()):
            raise ValueError('RUNTIME_LINK_ESCAPE')
    # Only interpreter entry points are needed; pip scripts contain upstream
    # build paths and the receiving Mac must never provision packages itself.
    for p in (home / 'bin').iterdir():
        if p.name not in ('python3', 'python3.14'):
            p.unlink()
    # No package management, development headers/static libs or idle/Tk GUI.
    for relative in ('include', 'share', 'lib/pkgconfig', 'lib/python3.14/site-packages',
                     'lib/python3.14/ensurepip', 'lib/python3.14/idlelib', 'lib/python3.14/tkinter'):
        path = home / relative
        if path.exists(): shutil.rmtree(path)
    for p in (home / 'lib').iterdir():
        if p.name not in ('python3.14', 'libpython3.14.dylib'):
            if p.is_dir(): shutil.rmtree(p)
            else: p.unlink()
    for p in (home / 'lib/python3.14/lib-dynload').glob('_tkinter*'): p.unlink()
    for p in list(home.rglob('__pycache__')):
        shutil.rmtree(p)
    for p in home.rglob('*.a'): p.unlink()
    licenses = resources / 'Licenses'
    licenses.mkdir(exist_ok=True)
    upstream = licenses / 'python-build-standalone'
    upstream.mkdir()
    with tarfile.open(notices_archive) as archive:
        found = []
        for member in archive:
            if member.isfile() and member.name.startswith('python/licenses/'):
                path = safe_member(member.name)
                (upstream / path.name).write_bytes(archive.extractfile(member).read())
                found.append(path.name)
        if not {'LICENSE.cpython.txt', 'LICENSE.openssl-3.txt', 'LICENSE.sqlite.txt'} <= set(found):
            raise ValueError('RUNTIME_LICENSES_MISSING')
    deps = resources / 'runtime/.tools/macos-deps'
    deps.mkdir(parents=True)
    for wheel in wheel_paths:
        with zipfile.ZipFile(wheel) as archive:
            for info in archive.infolist():
                path = safe_member(info.filename)
                if info.is_dir(): continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('WHEEL_SYMLINK')
                destination = deps.joinpath(*path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists(): raise ValueError('WHEEL_PATH_COLLISION')
                destination.write_bytes(archive.read(info))
    for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md'):
        shutil.copyfile(ROOT / name, licenses / name)
    shutil.copytree(ROOT / 'third_party/licenses', licenses / 'extraction-dependencies')
    (resources / 'portable-provenance.json').write_text(json.dumps(dict(python=python, wheels=wheels), indent=2)+'\n')
    return home / python['python_executable']


def native_files(root):
    for p in sorted(root.rglob('*')):
        if p.is_file() and not p.is_symlink():
            with p.open('rb') as f:
                if f.read(4) in MACHO: yield p


def audit_native(root):
    """Permit only system libraries and relocatable in-bundle install names."""
    count = 0
    for p in native_files(root):
        count += 1
        lines = subprocess.check_output(['/usr/bin/otool', '-L', str(p)], text=True).splitlines()[1:]
        for line in lines:
            if not line.startswith(('\t',' ')): continue
            dependency = line.strip().split(' (compatibility')[0]
            if not dependency.startswith(('/usr/lib/', '/System/Library/', '@loader_path/', '@executable_path/', '@rpath/')):
                raise ValueError('EXTERNAL_NATIVE_DEPENDENCY: ' + p.name)
        commands = subprocess.check_output(['/usr/bin/otool', '-l', str(p)], text=True)
        lines = commands.splitlines()
        for index, line in enumerate(lines):
            if line.strip() == 'cmd LC_RPATH':
                path = lines[index + 2].strip().split('path ', 1)[1].split(' (offset')[0]
                if not path.startswith(('@loader_path', '@executable_path', '/usr/lib', '/System/Library')):
                    raise ValueError('EXTERNAL_NATIVE_RPATH: ' + p.name)
    return count


def sign_native(root):
    # Sign libraries before executables and compute integrity hashes afterwards.
    paths = sorted(native_files(root), key=lambda p: p.suffix not in ('.so', '.dylib'))
    for p in paths:
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(p)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['download'])
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    download(args.directory)
