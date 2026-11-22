"""OVH release receipts, safe package extraction and authenticated Forgejo API."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tarfile
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = 'eezd/ovh'
FORGEJO_IMAGE = 'git.134333.xyz/eezd/ovh'
COMPLETION = 'release-complete.json'
PLATFORMS = ('linux/amd64', 'linux/arm64', 'windows/amd64', 'windows/arm64', 'darwin/amd64', 'darwin/arm64')


def run(*command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as target:
        target.write(json.dumps(value, indent=2, sort_keys=True) + '\n')
        target.flush()
        os.fsync(target.fileno())
    temporary.replace(path)


def archive_name(version, platform):
    extension = '.zip' if platform.startswith('windows/') else '.tar.gz'
    return f'ovh_{version}_{platform.replace("/", "_")}{extension}'


def binary_name(platform):
    return 'ovh-server-' + platform.replace('/', '-') + ('.exe' if platform.startswith('windows/') else '')


def payload_names(version):
    # Keep the updater's existing raw binary + checksums.txt contract in addition to the six archives.
    return [archive_name(version, p) for p in PLATFORMS] + [binary_name(p) for p in PLATFORMS]


def extract_image_package(package, target):
    with tarfile.open(package) as archive:
        members = archive.getmembers()
        require(len(members) == 2 and {m.name for m in members} == {'ovh-server', 'LICENSE'}
                and all(m.isfile() for m in members), 'Unexpected image package contents')
        target.mkdir(parents=True, exist_ok=True)
        for member in members:
            path = target / member.name
            with archive.extractfile(member) as source, path.open('wb') as output:
                while chunk := source.read(1024 * 1024):
                    output.write(chunk)
            path.chmod(0o755 if member.name == 'ovh-server' else 0o644)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class API:
    def __init__(self, root, token):
        parsed = urllib.parse.urlsplit(root)
        require(root.rstrip('/') == 'https://git.134333.xyz/api/v1' and parsed.username is None,
                'Unexpected Forgejo API origin')
        require(token, 'Missing Actions Secret RELEASE_TOKEN')
        self.root = root.rstrip('/')
        self.headers = {'Authorization': 'token ' + token, 'User-Agent': 'OVH-Forgejo-Release',
                        'Accept': 'application/json'}
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, path, data=None, method=None, *, missing=False, content_type=None):
        headers = self.headers.copy()
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
            content_type = 'application/json'
        if content_type:
            headers['Content-Type'] = content_type
        request = urllib.request.Request(self.root + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=120) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
            if missing and code == 404:
                return None
            raise RuntimeError(f'{method or "GET"} {path}: HTTP {code}; no automatic retry') from None
        except (OSError, urllib.error.URLError):
            raise RuntimeError(f'{method or "GET"} {path}: network failure; remote write may have succeeded') from None
        return json.loads(body) if body else None

    def pages(self, path, *, missing=False):
        separator = '&' if '?' in path else '?'
        seen = set()
        for page in range(1, 10001):
            items = self.request(f'{path}{separator}page={page}&limit=50', missing=missing and page == 1)
            require(items is None or isinstance(items, list), f'Invalid listing: {path}')
            if not items:
                return
            for item in items:
                require(item['id'] not in seen, f'Repeated pagination entry: {path}')
                seen.add(item['id'])
                yield item
        raise ValueError(f'Pagination did not finish: {path}')

    def repo(self, path='', **kwargs):
        return self.request('/repos/' + REPOSITORY + path, **kwargs)

    def release(self, version):
        return self.repo('/releases/tags/' + version, missing=True)

    def assets(self, release):
        # Forgejo returns the complete array here; pagination parameters are ignored.
        path = f'/repos/{REPOSITORY}/releases/{release["id"]}/assets'
        assets = self.request(path)
        require(isinstance(assets, list), 'Invalid release attachment list')
        ids, names = set(), set()
        for asset in assets:
            require(isinstance(asset, dict) and type(asset.get('id')) is int and asset['id'] > 0
                    and isinstance(asset.get('name'), str) and asset['name']
                    and asset['id'] not in ids and asset['name'] not in names,
                    'Invalid or duplicate release attachment identity')
            ids.add(asset['id'])
            names.add(asset['name'])
        return assets

    def download(self, asset):
        url = asset['browser_download_url']
        parsed = urllib.parse.urlsplit(url)
        require(parsed.scheme == 'https' and parsed.netloc == 'git.134333.xyz'
                and parsed.username is None and parsed.password is None, 'Unexpected release download origin')
        request = urllib.request.Request(url, headers=self.headers)
        # This deployment serves attachments at the same origin; redirects are not silently trusted.
        with self.opener.open(request, timeout=120) as response:
            return response.read()

    def asset_bytes(self, release, name):
        matches = [a for a in self.assets(release) if a['name'] == name]
        require(len(matches) == 1, f'Expected exactly one release asset: {name}')
        return self.download(matches[0])

    def upload(self, release, path):
        path = Path(path)
        existing = [a for a in self.assets(release) if a['name'] == path.name]
        if existing:
            require(len(existing) == 1 and hashlib.sha256(self.download(existing[0])).hexdigest() == digest(path),
                    f'Existing asset conflicts: {path.name}')
            return
        require(release['draft'] != (path.name == COMPLETION),
                f'Asset cannot be added in this release state: {path.name}')
        boundary = 'ovh-' + secrets.token_hex(12)
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="attachment"; '
                f'filename="{path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        body += path.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
        self.repo(f'/releases/{release["id"]}/assets?name={urllib.parse.quote(path.name)}',
                  data=body, method='POST', content_type=f'multipart/form-data; boundary={boundary}')
        require(hashlib.sha256(self.asset_bytes(release, path.name)).hexdigest() == digest(path),
                f'Uploaded asset verification failed: {path.name}')


def forgejo_client():
    return API(os.environ['FORGEJO_API_URL'], os.environ['FORGEJO_RELEASE_TOKEN'])
