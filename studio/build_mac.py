"""Build a local, ad hoc signed Mac window with the same reviewed source archive."""
import argparse
import hashlib
from pathlib import Path
import platform
import plistlib
import subprocess
import tempfile
import zipfile
import io

import package_mac
from build_id import VERSION, BUILD

ROOT = Path(__file__).resolve().parent.parent


def build(destination, smoke=False):
    root = destination.resolve()
    root.mkdir(mode=0o700)
    app = root / 'Clauck Studio.app'
    contents = app / 'Contents'
    mac = contents / 'MacOS'
    resources = contents / 'Resources'
    resources.mkdir(parents=True)
    mac.mkdir()
    with zipfile.ZipFile(io.BytesIO(package_mac.build())) as reader:
        for name in package_mac.FILES + ['SHA256SUMS']:
            target = resources / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(reader.read('Clauck Studio/' + name))
            if name.endswith('.command'):
                target.chmod(0o755)

    # Test what will ship. Named modules fail closed if the allowlist misses
    # a test or runtime dependency. No credentials, models or live jobs.
    subprocess.run(['/usr/bin/python3', '-B', '-E', '-s', '-m', 'unittest',
                    'test_first_send', 'test_numbered_zip', 'test_builder_files', 'test_foreground_access', 'test_interrupted_manual',
                    'test_run_repair', 'test_local_review', 'test_requirement_check', 'test_repair_edges', 'test_manual_repair', 'test_run_outputs',
                    'test_showcase', 'test_replay_collections', 'test_comparison_rules',
                    'test_transfers', 'test_activity_meta'],
                   cwd=resources/'studio', check=True)

    info = dict(CFBundlePackageType='APPL',CFBundleExecutable='ClauckStudio',
                CFBundleName='Clauck Studio',CFBundleDisplayName='Clauck Studio',
                CFBundleIdentifier='org.clauck.studio.preview',
                CFBundleShortVersionString=VERSION,CFBundleVersion=str(BUILD),
                ClauckLocalUpdate=not smoke,
                NSHighResolutionCapable=True,LSMinimumSystemVersion='14.0',
                CFBundleIconFile='Studio.icns',
                NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True))
    (contents/'Info.plist').write_bytes(plistlib.dumps(info))
    with tempfile.TemporaryDirectory() as d:
        temp = Path(d)
        def compile_swift(source, arch, target):
            swift = ['/usr/bin/xcrun','swiftc','-swift-version','5','-O','-target',
                     arch+'-apple-macos14.0','-module-cache-path',str(temp/'modules'),
                     '-file-prefix-map',str(ROOT)+'=.']
            if smoke:
                swift += ['-D','SMOKE']
            if source.endswith('/Icon.swift'):
                swift += ['-D','EXPORT_STUDIO_ICON']
            else:
                swift += ['studio/mac/Icon.swift']
            subprocess.run(swift+['-parse-as-library',source,'-o',str(target)],cwd=ROOT,check=True)

        binary = mac/'ClauckStudio'
        if smoke:
            compile_swift('studio/mac/Main.swift', platform.machine(), binary)
        else:
            arches = ['arm64','x86_64']
            for arch in arches:
                compile_swift('studio/mac/Main.swift', arch, temp/arch)
            subprocess.run(['/usr/bin/lipo','-create',*(temp/a for a in arches),'-output',binary],check=True)
            for arch in arches:
                subprocess.run(['/usr/bin/lipo',binary,'-verify_arch',arch],check=True)
        compile_swift('studio/mac/Icon.swift', platform.machine(), temp/'icon')
        subprocess.run([temp/'icon',resources/'Studio.icns'],check=True)
    subprocess.run(['/usr/bin/codesign','--force','--sign','-','--timestamp=none',app],check=True)
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',app],check=True)
    if not smoke:
        zip_path = root / 'Clauck-Studio-Mac.zip'
        subprocess.run(['/usr/bin/ditto','-c','-k','--norsrc','--keepParent',app,zip_path],check=True)
        with zipfile.ZipFile(zip_path) as result:
            if result.testzip() is not None:
                raise ValueError('ZIP readback failed')
        from update_mac import identity
        print('Bundle SHA-256', identity(app)['sha256'])
        print('Archive SHA-256', hashlib.sha256(zip_path.read_bytes()).hexdigest(), zip_path.name)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='New build directory')
    parser.add_argument('--smoke',action='store_true',help='Build a local self-test instead of a release binary')
    args = parser.parse_args()
    print(build(args.destination, args.smoke))
