"""Trusted build driver; executed only inside an unprivileged disposable candidate container."""
import os
from pathlib import Path
import re
import subprocess
import tarfile
import zipfile

from release import PLATFORMS, archive_name, binary_name, digest, payload_names, require, write_json

source = Path('/work')
output = source / 'downloads'
commit, version = os.environ['OVH_BUILD_SHA'], os.environ['OVH_BUILD_VERSION']
require(re.fullmatch('[0-9a-f]{40}', commit) and re.fullmatch('[0-9]{8}-[0-9a-f]{8}', version)
        and version.endswith(commit[:8]), 'Invalid candidate source identity')
subprocess.run(['sh', '/control/scripts/ci-check.sh'], check=True)
output.mkdir()
for platform in PLATFORMS:
    system, arch = platform.split('/')
    binary = output / binary_name(platform)
    environment = {**os.environ, 'CGO_ENABLED': '0', 'GOOS': system, 'GOARCH': arch}
    subprocess.run(['go', 'build', '-tags', 'ui', '-trimpath',
                    '-ldflags', '-s -w -X github.com/ovh-buy/server/internal/handlers.Version=' + version,
                    '-o', str(binary), '.'], cwd=source / 'server', env=environment, check=True)
    name = 'ovh-server.exe' if system == 'windows' else 'ovh-server'
    package = output / archive_name(version, platform)
    if system == 'windows':
        with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.write(binary, name)
            archive.write(source / 'LICENSE', 'LICENSE')
    else:
        with tarfile.open(package, 'w:gz') as archive:
            archive.add(binary, arcname=name)
            archive.add(source / 'LICENSE', arcname='LICENSE')
files = {name: {'sha256': digest(output / name), 'size': (output / name).stat().st_size}
         for name in payload_names(version)}
(output / 'SHA256SUMS').write_text(''.join(files[archive_name(version, p)]['sha256'] + '  '
                                         + archive_name(version, p) + '\n' for p in PLATFORMS))
(output / 'checksums.txt').write_text(''.join(files[binary_name(p)]['sha256'] + '  ' + binary_name(p) + '\n'
                                          for p in PLATFORMS))
write_json(output / 'build.json', {
    'schema': 1, 'version': version, 'commit': commit, 'mode': 'release',
    'run_id': int(os.environ['CI_RUN_ID']), 'platforms': list(PLATFORMS), 'files': files,
    'runtime_tested': ['linux/amd64'],
})
