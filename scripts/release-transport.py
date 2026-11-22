"""Explicit per-run Git/Registry authentication; no GitHub integration or host credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

PLATFORMS = ('linux/amd64', 'linux/arm64')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Runtime:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.config = self.directory / 'gitconfig'
        self.authfile = self.directory / 'registry.json'

    def run(self, args, phase, *, cwd=None, allowed=(0,), input=None):
        environment = {
            'PATH': os.environ.get('PATH', os.defpath), 'HOME': str(self.directory),
            'XDG_CONFIG_HOME': str(self.directory), 'LC_ALL': 'C', 'GIT_TERMINAL_PROMPT': '0',
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_SYSTEM': '/dev/null',
            'GIT_CONFIG_GLOBAL': str(self.config), 'REGISTRY_AUTH_FILE': str(self.authfile),
        }
        result = subprocess.run(args, cwd=cwd or self.directory, input=input, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=environment)
        require(result.returncode in allowed, f'{phase} failed (exit {result.returncode})')
        return result

    @staticmethod
    def write_private(path, content):
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            output.write(content)

    def login_registry(self, registry, login, token):
        self.run(['skopeo', 'login', '--authfile', str(self.authfile), '--username', login,
                  '--password-stdin', registry], 'Registry login', input=(token + '\n').encode())
        os.chmod(self.authfile, 0o600)


run = None


def read_manifest(ref, authfile, *, allow_missing=False):
    result = run(['skopeo', 'inspect', '--raw', '--authfile', authfile, 'docker://' + ref],
                 'Read OCI manifest', allowed=(0, 1, 2))
    if result.returncode != 0:
        if allow_missing and any(code in result.stderr.lower() for code in (b'manifest unknown', b'name unknown')):
            return None
        raise RuntimeError('OCI inspection failed; verify authentication and Registry state')
    return result.stdout


def verify_image(ref, image, authfile, *, allow_missing=False):
    raw = read_manifest(ref, authfile, allow_missing=allow_missing)
    if raw is None:
        return False
    require('sha256:' + hashlib.sha256(raw).hexdigest() == image['digest'], 'OCI index digest differs')
    manifests = json.loads(raw)['manifests']
    require(len(manifests) == 2 and set(image['platforms']) == set(PLATFORMS),
            'OCI must contain exactly the two release architectures')
    for platform, expected in image['platforms'].items():
        system, arch = platform.split('/')
        matches = [m['digest'] for m in manifests if m.get('platform', {}).get('os') == system
                   and m.get('platform', {}).get('architecture') == arch]
        require(matches == [expected], 'OCI platform digest differs: ' + platform)
        repository = ref.rsplit('@', 1)[0] if '@' in ref else ref.rsplit(':', 1)[0]
        child = read_manifest(repository + '@' + expected, authfile)
        require('sha256:' + hashlib.sha256(child).hexdigest() == expected, 'OCI child digest differs: ' + platform)
    return True


def select_latest(versions, snapshot):
    records = [v for v in versions if v.source_branch == 'main']
    if not records:
        return None
    head = snapshot.heads['refs/heads/main']
    require(all(snapshot.ancestor(v.sha, head) for v in records), 'Completed main version left main history')
    candidates = [v for v in records if all(snapshot.ancestor(other.sha, v.sha) for other in records)]
    require(len(candidates) == 1, 'No unique latest main ancestor')
    return candidates[0]
