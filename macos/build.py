"""Build a private native app offline using an already reviewed Python runtime.

No downloads, personal archives, reports or launchers are copied into the app.
The resulting development app pins the supplied Python executable on this Mac.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def build(destination, reviewed_runtime):
    os.umask(0o077)
    destination=destination.absolute()
    lock=json.loads((reviewed_runtime/'locks/macos-preview-installed.json').read_text())
    if digest(Path(sys.executable).resolve())!=lock['python_sha256']:raise ValueError('PYTHON_CHANGED')
    deps={p:h for p,h in lock['files'].items() if p.startswith('.tools/macos-deps/')}
    if not deps:raise ValueError('MISSING_REVIEWED_DEPENDENCIES')
    for name,expected in deps.items():
        source=reviewed_runtime/name
        if source.is_symlink() or source.resolve()!=source or digest(source)!=expected:raise ValueError('DEPENDENCY_CHANGED')
    destination.mkdir(mode=0o700,parents=True,exist_ok=False)
    contents=destination/'Contents'; resources=contents/'Resources'; runtime=resources/'runtime'
    (contents/'MacOS').mkdir(parents=True);runtime.mkdir(parents=True)
    for name in ('core','worker','confinement','launcher','batch','batch_worker','batch_launcher','gui_bridge','preservation','ai_review','duplicates'):
        path=runtime/'preview'/f'{name}.py';path.parent.mkdir(exist_ok=True);shutil.copyfile(ROOT/'preview'/path.name,path)
    shutil.copytree(ROOT/'preview/local_ai',runtime/'preview/local_ai',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    (runtime/'preview/photos').mkdir();shutil.copyfile(ROOT/'preview/photos/report.py',runtime/'preview/photos/report.py')
    migrations=runtime/'src/wamedia_spike/migrations';migrations.mkdir(parents=True)
    for source in sorted((ROOT/'src/wamedia_spike/migrations').glob('*.sql')):shutil.copyfile(source,migrations/source.name)
    (runtime/'locks').mkdir();shutil.copyfile(ROOT/'locks/macos-preview-dependencies.json',runtime/'locks/macos-preview-dependencies.json')
    for name in deps:
        path=runtime/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(reviewed_runtime/name,path)
    files={str(p.relative_to(runtime)):digest(p) for p in sorted(runtime.rglob('*')) if p.is_file()}
    (runtime/'locks/macos-preview-installed.json').write_text(json.dumps(dict(files=files,python_sha256=lock['python_sha256'],python_version=sys.version.split()[0]),indent=2)+'\n')
    (resources/'runtime-config.json').write_text(json.dumps(dict(python=sys.executable)))
    shutil.copyfile(ROOT/'design/icon/AppIcon.icns',resources/'AppIcon.icns')
    executable=contents/'MacOS/Wamedia'
    with tempfile.TemporaryDirectory(prefix='wamedia-app-swift-',dir='/private/tmp') as cache:
        subprocess.run(['xcrun','swiftc','-swift-version','5','-O','-target',platform.machine()+'-apple-macosx13.0','-module-cache-path',cache,
                        str(ROOT/'preview/photos/PhotosCore.swift'),str(ROOT/'macos/Gallery.swift'),str(ROOT/'macos/ComparisonReview.swift'),str(ROOT/'macos/PhotoSaving.swift'),str(ROOT/'macos/PreservationUI.swift'),str(ROOT/'macos/Design.swift'),str(ROOT/'macos/InspectorMetadata.swift'),str(ROOT/'macos/FastReview.swift'),str(ROOT/'macos/FastReviewActions.swift'),str(ROOT/'macos/ReviewKeys.swift'),str(ROOT/'macos/AIReview.swift'),str(ROOT/'macos/AISuggestion.swift'),str(ROOT/'macos/DuplicatePresentation.swift'),str(ROOT/'macos/Duplicates.swift'),str(ROOT/'macos/App.swift'),'-o',str(executable)],check=True)
    with tempfile.TemporaryDirectory(prefix='wamedia-image-swift-',dir='/private/tmp') as cache:
        subprocess.run(['xcrun','swiftc','-parse-as-library','-swift-version','5','-O','-target',platform.machine()+'-apple-macosx13.0','-module-cache-path',cache,str(ROOT/'macos/ImageFeatures.swift'),'-o',str(contents/'MacOS/WamediaImageFeatures')],check=True)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(contents/'MacOS/WamediaImageFeatures')],check=True)
    (contents/'Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier='local.wamedia.archiver',CFBundleName='Wamedia',CFBundleDisplayName='Wamedia',
        CFBundleExecutable='Wamedia',CFBundleIconFile='AppIcon',CFBundlePackageType='APPL',CFBundleVersion='15',CFBundleShortVersionString='0.15',
        LSMinimumSystemVersion='13.0',NSHighResolutionCapable=True,
        NSPhotoLibraryUsageDescription='Comprova duplicats i guarda només els fitxers que tries, després de confirmar el pla. Verifica els originals guardats. No esborra res. Les descàrregues d’iCloud requereixen una opció explícita.')))
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(destination)],check=True)
    # Running the broker must not mutate signed resources with __pycache__.
    # Omit -B here deliberately to test its defensive interpreter setting.
    with tempfile.TemporaryDirectory(prefix='wamedia-bundle-check-',dir='/private/tmp') as check:
        result=subprocess.run([sys.executable,'-I','-S',str(runtime/'preview/gui_bridge.py'),str(Path(check)/'storage')],
                              input=b'{"operation":"list"}\n',capture_output=True,check=True)
        if result.stderr or json.loads(result.stdout)['data']['archives']!=[]:raise ValueError('BUNDLE_STARTUP_CHECK_FAILED')
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(destination)],check=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path);parser.add_argument('--reviewed-runtime',type=Path,required=True)
    args=parser.parse_args();build(args.destination,args.reviewed_runtime)
