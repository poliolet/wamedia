"""Build a separate native candidate offline; never installs or reads user archives.

Use --portable-inputs for an app containing its own pinned interpreter, or
--reviewed-runtime for the legacy development build with an external Python.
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
import portable_runtime

ROOT=Path(__file__).resolve().parents[1]


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def build(destination, reviewed_runtime=None, portable_inputs=None):
    os.umask(0o077)
    destination=destination.absolute()
    if bool(reviewed_runtime) == bool(portable_inputs):raise ValueError('CHOOSE_ONE_RUNTIME')
    deps={};lock={}
    if reviewed_runtime:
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
    shutil.copyfile(ROOT/'preview/photos/report.html',runtime/'preview/photos/report.html')
    shutil.copyfile(ROOT/'macos/Localization/catalog.json',runtime/'preview/photos/catalog.json')
    migrations=runtime/'src/wamedia_spike/migrations';migrations.mkdir(parents=True)
    for source in sorted((ROOT/'src/wamedia_spike/migrations').glob('*.sql')):shutil.copyfile(source,migrations/source.name)
    (runtime/'locks').mkdir();shutil.copyfile(ROOT/'locks/macos-preview-dependencies.json',runtime/'locks/macos-preview-dependencies.json')
    for name in deps:
        path=runtime/name;path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(reviewed_runtime/name,path)
    if portable_inputs:
        python=portable_runtime.install(resources,portable_inputs)
        portable_runtime.audit_native(resources)
        portable_runtime.sign_native(resources)
        config=dict(mode='bundled',python_relative=str(python.relative_to(resources)))
    else:
        python=Path(sys.executable)
        config=dict(mode='development',python=str(python))
    files={str(p.relative_to(runtime)):digest(p) for p in sorted(runtime.rglob('*')) if p.is_file()}
    installed=dict(files=files,python_sha256=digest(python.resolve()),python_version=subprocess.check_output([str(python),'-B','-I','-S','-c','import platform;print(platform.python_version())'],text=True).strip())
    if portable_inputs:
        home=resources/'python'
        installed['python_files']={str(p.relative_to(home)):digest(p) for p in sorted(home.rglob('*')) if p.is_file() and not p.is_symlink()}
        installed['python_links']={str(p.relative_to(home)):os.readlink(p) for p in sorted(home.rglob('*')) if p.is_symlink()}
    (runtime/'locks/macos-preview-installed.json').write_text(json.dumps(installed,indent=2)+'\n')
    (resources/'runtime-config.json').write_text(json.dumps(config))
    shutil.copyfile(ROOT/'design/icon/AppIcon.icns',resources/'AppIcon.icns')
    shutil.copytree(ROOT/'macos/Localization',resources/'Localization')
    for language in ('ca','es','en'):
        folder=resources/(language+'.lproj');folder.mkdir()
        shutil.copyfile(ROOT/'macos/Localization'/language/'InfoPlist.strings',folder/'InfoPlist.strings')
    executable=contents/'MacOS/Wamedia'
    with tempfile.TemporaryDirectory(prefix='wamedia-app-swift-',dir='/private/tmp') as cache:
        subprocess.run(['xcrun','swiftc','-swift-version','5','-O','-target',platform.machine()+'-apple-macosx13.0','-module-cache-path',cache,
                        str(ROOT/'preview/photos/PhotosCore.swift'),str(ROOT/'macos/Gallery.swift'),str(ROOT/'macos/ComparisonReview.swift'),str(ROOT/'macos/PhotoSaving.swift'),str(ROOT/'macos/PreservationUI.swift'),str(ROOT/'macos/Design.swift'),str(ROOT/'macos/InspectorMetadata.swift'),str(ROOT/'macos/FastReview.swift'),str(ROOT/'macos/FastReviewActions.swift'),str(ROOT/'macos/ReviewKeys.swift'),str(ROOT/'macos/AIReview.swift'),str(ROOT/'macos/AISuggestion.swift'),str(ROOT/'macos/DuplicatePresentation.swift'),str(ROOT/'macos/Duplicates.swift'),str(ROOT/'macos/RuntimeConfiguration.swift'),str(ROOT/'macos/Localization.swift'),str(ROOT/'macos/LanguageUI.swift'),str(ROOT/'macos/SettingsWindow.swift'),str(ROOT/'macos/LanguageSmoke.swift'),str(ROOT/'macos/ReportPresentation.swift'),str(ROOT/'macos/App.swift'),'-o',str(executable)],check=True)
    with tempfile.TemporaryDirectory(prefix='wamedia-image-swift-',dir='/private/tmp') as cache:
        subprocess.run(['xcrun','swiftc','-parse-as-library','-swift-version','5','-O','-target',platform.machine()+'-apple-macosx13.0','-module-cache-path',cache,str(ROOT/'macos/ImageFeatures.swift'),'-o',str(contents/'MacOS/WamediaImageFeatures')],check=True)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(contents/'MacOS/WamediaImageFeatures')],check=True)
    (contents/'Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier='local.wamedia.archiver',CFBundleName='Wamedia',CFBundleDisplayName='Wamedia',
        CFBundleExecutable='Wamedia',CFBundleIconFile='AppIcon',CFBundlePackageType='APPL',CFBundleVersion='18',CFBundleShortVersionString='0.18',CFBundleDevelopmentRegion='en',CFBundleLocalizations=['ca','es','en'],
        LSMinimumSystemVersion='13.0',NSHighResolutionCapable=True,
        NSPhotoLibraryUsageDescription='Checks duplicates and saves only the files you choose, after confirmation. Verifies saved originals. Deletes nothing. iCloud downloads require explicit opt-in.')))
    if portable_inputs:
        portable_runtime.audit_native(contents)
        # Runtime resources must remain readable after copying between accounts.
        for path in [destination,*destination.rglob('*')]:
            if not path.is_symlink():path.chmod(0o755 if path.is_dir() or os.access(path,os.X_OK) else 0o644)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(destination)],check=True)
    # Running the broker must not mutate signed resources with __pycache__.
    # -B must apply before interpreter/stdlib startup, not only broker imports.
    with tempfile.TemporaryDirectory(prefix='wamedia-bundle-check-',dir='/private/tmp') as check:
        result=subprocess.run([str(python),'-B','-I','-S',str(runtime/'preview/gui_bridge.py'),str(Path(check)/'storage')],
                              input=b'{"operation":"list"}\n',capture_output=True,check=True)
        if result.stderr or json.loads(result.stdout)['data']['archives']!=[]:raise ValueError('BUNDLE_STARTUP_CHECK_FAILED')
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(destination)],check=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--reviewed-runtime',type=Path)
    group.add_argument('--portable-inputs',type=Path)
    args=parser.parse_args();build(args.destination,args.reviewed_runtime,args.portable_inputs)
