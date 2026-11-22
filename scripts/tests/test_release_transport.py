"""Offline transport contracts: synthetic credentials, OCI bytes and malicious archives."""
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release import API, extract_image_package

transport = importlib.import_module('release-transport')
manual = importlib.import_module('manual-release')


class TransportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_transport_processes_never_inherit_host_authentication(self):
        runtime = transport.Runtime(self.root)
        with patch.dict(os.environ, {'HOME': '/host/home', 'FORGEJO_RELEASE_TOKEN': 'synthetic-secret',
                                    'GIT_CONFIG_COUNT': '1', 'GIT_DIR': '/host/git',
                                    'DOCKER_CONFIG': '/host/docker', 'REGISTRY_AUTH_FILE': '/host/auth'}), \
             patch.object(transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as command:
            runtime.run(['git', 'status'], 'fixture')
        env = command.call_args.kwargs['env']
        self.assertEqual(env['HOME'], str(self.root))
        self.assertEqual(env['GIT_CONFIG_GLOBAL'], str(runtime.config))
        self.assertEqual(env['REGISTRY_AUTH_FILE'], str(runtime.authfile))
        for key in ('FORGEJO_RELEASE_TOKEN', 'GIT_CONFIG_COUNT', 'GIT_DIR', 'DOCKER_CONFIG'):
            self.assertNotIn(key, env)
        self.assertNotIn('synthetic-secret', str(command.call_args))

    def test_exact_url_credentials_are_private_and_never_command_arguments(self):
        token = 'synthetic:@/secret'
        with patch.dict(os.environ, {'FORGEJO_RELEASE_TOKEN': token}), \
             patch.object(transport.Runtime, 'login_registry') as login:
            runtime = manual.configure_auth(self.root)
        credential = self.root / 'forgejo.credentials'
        self.assertEqual(credential.stat().st_mode & 0o777, 0o600)
        self.assertEqual(runtime.config.stat().st_mode & 0o777, 0o600)
        self.assertIn('@git.134333.xyz/eezd/ovh.git', credential.read_text())
        self.assertIn('useHttpPath = true', runtime.config.read_text())
        self.assertIn('[credential "https://git.134333.xyz/eezd/ovh.git"]', runtime.config.read_text())
        login.assert_called_once_with('git.134333.xyz', 'eezd', token)
        with patch.dict(os.environ, {'FORGEJO_RELEASE_TOKEN': ''}), \
             patch.object(Path, 'read_text') as read:
            with self.assertRaisesRegex(ValueError, 'RELEASE_TOKEN'):
                manual.configure_auth(self.root)
            read.assert_not_called()

    def image(self):
        children = {'linux/amd64': b'{"schemaVersion":2,"arch":"amd64"}',
                    'linux/arm64': b'{"schemaVersion":2,"arch":"arm64"}'}
        digests = {p: 'sha256:' + hashlib.sha256(raw).hexdigest() for p, raw in children.items()}
        raw = json.dumps({'manifests': [{'platform': {'os': p.split('/')[0], 'architecture': p.split('/')[1]},
                                        'digest': value} for p, value in digests.items()]}).encode()
        image = {'digest': 'sha256:' + hashlib.sha256(raw).hexdigest(), 'platforms': digests}
        return raw, children, image

    def test_oci_checks_index_and_each_child_by_exact_bytes(self):
        raw, children, image = self.image()
        for bad in (None, 'index', 'linux/amd64', 'linux/arm64'):
            calls = []
            def read(reference, authfile, **kwargs):
                calls.append(reference)
                if '@' not in reference:
                    return raw + (b' ' if bad == 'index' else b'')
                for p, expected in image['platforms'].items():
                    if reference.endswith('@' + expected):
                        return children[p] + (b' ' if bad == p else b'')
                self.fail('Unexpected manifest reference')
            with self.subTest(bad=bad), patch.object(transport, 'read_manifest', side_effect=read):
                if bad is None:
                    self.assertTrue(transport.verify_image('git.example.invalid/ovh:version', image, 'synthetic'))
                    self.assertEqual(len(calls), 3)
                else:
                    with self.assertRaisesRegex(RuntimeError, 'digest differs'):
                        transport.verify_image('git.example.invalid/ovh:version', image, 'synthetic')

    def test_authenticated_and_anonymous_checks_have_distinct_empty_credentials(self):
        runtime = transport.Runtime(self.root)
        observed = []
        def verify(reference, image, authfile):
            if authfile != str(runtime.authfile):
                observed.append(json.loads(Path(authfile).read_text()))
                self.assertNotEqual(transport.run, runtime.run)
            return True
        with patch.object(manual, 'AUTH', runtime), patch.object(transport, 'run', runtime.run), \
             patch.object(transport, 'verify_image', side_effect=verify) as check:
            manual.verify_image('synthetic', {}, self.root)
            self.assertEqual(transport.run, runtime.run)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(observed, [{'auths': {}}])
        self.assertFalse(list(self.root.glob('anonymous-*')))

    def test_latest_is_main_ancestry_not_date_or_sha_sort(self):
        a = SimpleNamespace(sha='a', source_branch='main')
        b = SimpleNamespace(sha='b', source_branch='main')
        dev = SimpleNamespace(sha='dev', source_branch='dev')
        snapshot = SimpleNamespace(heads={'refs/heads/main': 'b'},
                                   ancestor=lambda x, y: x == y or (x, y) == ('a', 'b'))
        self.assertIs(transport.select_latest([b, a, dev], snapshot), b)
        with self.assertRaisesRegex(RuntimeError, 'left main history'):
            transport.select_latest([a, SimpleNamespace(sha='fork', source_branch='main')], snapshot)

    def test_forgejo_index_copies_never_recurse_or_fall_back_to_all(self):
        with patch.object(manual, 'AUTH', SimpleNamespace(authfile='synthetic-auth')), \
             patch.object(manual, 'run') as command:
            for tag in ('20261121-aaaaaaaa', 'latest'):
                manual.copy_image('oci-archive:synthetic', manual.FORGEJO_IMAGE + ':' + tag)
            for call in command.call_args_list:
                self.assertEqual(call.args[:4], ('skopeo', 'copy', '--multi-arch=index-only', '--preserve-digests'))
                self.assertNotIn('--all', call.args)
            command.reset_mock(side_effect=True)
            command.side_effect = RuntimeError('index-only unsupported')
            with self.assertRaisesRegex(RuntimeError, 'index-only unsupported'):
                manual.copy_image('oci-archive:synthetic', manual.FORGEJO_IMAGE + ':latest')
            self.assertEqual(command.call_count, 1)

    def test_architecture_tags_precede_index_and_all_three_digests_are_read_back(self):
        _, _, image = self.image()
        version = '20261121-aaaaaaaa'
        image['ref'] = manual.FORGEJO_IMAGE + ':' + version
        image['tags'] = manual.image_tag_digests(version, image)
        registry, commands = {}, []
        def run(*args):
            commands.append(args)
            tag = args[-1].rsplit(':', 1)[1]
            registry[tag] = image['tags'][tag]
        with patch.object(manual, 'AUTH', SimpleNamespace(authfile='synthetic-auth')), \
             patch.object(manual, 'run', side_effect=run), \
             patch.object(manual, 'registry_digest', side_effect=lambda repository, tag: registry.get(tag)) as read:
            manual.publish_image('oci-archive:synthetic', version, image)
        self.assertEqual([c[-1].rsplit(':', 1)[1] for c in commands],
                         [version + '-amd64', version + '-arm64', version])
        for arch, call in zip(('amd64', 'arm64'), commands):
            self.assertEqual(call[:6], ('skopeo', '--override-os', 'linux', '--override-arch', arch, 'copy'))
            self.assertIn('--preserve-digests', call)
            self.assertIn('oci-archive:synthetic', call)
            self.assertNotIn('--all', call)
        self.assertIn('--multi-arch=index-only', commands[-1])
        self.assertEqual([c.args[1] for c in read.call_args_list[-3:]], list(image['tags']))
        self.assertEqual(registry, image['tags'])

    def test_image_extraction_rejects_links_and_paths(self):
        for bad in (None, 'link', 'path'):
            package = self.root / 'package.tar.gz'
            with tarfile.open(package, 'w:gz') as archive:
                for name in ('ovh-server', 'LICENSE'):
                    member = tarfile.TarInfo('../ovh-server' if bad == 'path' and name == 'ovh-server' else name)
                    member.size = 1
                    if bad == 'link' and name == 'ovh-server':
                        member.type, member.linkname, member.size = tarfile.SYMTYPE, '/host/private', 0
                    archive.addfile(member, io.BytesIO(b'x') if member.isfile() else None)
            with self.subTest(bad=bad):
                if bad is None:
                    extract_image_package(package, self.root / 'image')
                    self.assertEqual((self.root / 'image/ovh-server').read_bytes(), b'x')
                else:
                    with self.assertRaisesRegex(ValueError, 'contents'):
                        extract_image_package(package, self.root / 'bad')

    def test_assets_reads_complete_forgejo_array_once_without_pagination(self):
        api = API('https://git.134333.xyz/api/v1', 'synthetic-secret')
        assets = [{'id': n + 1, 'name': f'asset-{n}'} for n in range(80)]
        with patch.object(api, 'request', return_value=assets) as request:
            self.assertEqual(api.assets({'id': 9}), assets)
        request.assert_called_once_with('/repos/eezd/ovh/releases/9/assets')
        for invalid in (None, {}, [assets[0], assets[0]],
                        [{'id': 1, 'name': 'same'}, {'id': 2, 'name': 'same'}],
                        [{'id': True, 'name': 'invalid'}]):
            with self.subTest(invalid=invalid), patch.object(api, 'request', return_value=invalid):
                with self.assertRaisesRegex(ValueError, 'attachment'):
                    api.assets({'id': 9})
        with patch.object(api, 'request', side_effect=RuntimeError('HTTP 403')):
            with self.assertRaisesRegex(RuntimeError, 'HTTP 403'):
                api.assets({'id': 9})

    def test_checksum_contract_separates_six_archives_and_six_updater_binaries(self):
        version = '20261108-aaaaaaaa'
        files = {}
        for name in manual.payload_names(version):
            path = self.root / name
            path.write_bytes(name.encode())
            files[name] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size': path.stat().st_size}
        build = {'version': version, 'files': files}
        lines = lambda names: ''.join(files[n]['sha256'] + '  ' + n + '\n' for n in names)
        (self.root / 'SHA256SUMS').write_text(lines(manual.package_names(version)))
        (self.root / 'checksums.txt').write_text(lines(manual.payload_names(version)[6:]))
        manual.verify_checksums(self.root, build)
        (self.root / 'SHA256SUMS').write_text(lines(manual.payload_names(version)))
        with self.assertRaisesRegex(ValueError, 'Checksum manifest conflicts'):
            manual.verify_checksums(self.root, build)

    def test_api_rejects_other_origins_before_using_token(self):
        for root in ('https://github.com/api/v1', 'http://git.134333.xyz/api/v1'):
            with self.assertRaisesRegex(ValueError, 'origin'):
                API(root, 'synthetic-secret')
