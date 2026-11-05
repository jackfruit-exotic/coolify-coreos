#!/usr/bin/env python3
"""Exercise real helpers and entry points with disposable data and mocked host commands.

Paths represent the default /data layout and writable /var/lib layout. All writes
and command logs use tempfile directories; no real daemon or package manager runs.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]


def run(args, **kwargs):
    return subprocess.run(args, text=True, capture_output=True, **kwargs)


def php_helpers(base, paths):
    shared = (ROOT / 'bootstrap/helpers/shared.php').read_text()
    sudo = (ROOT / 'bootstrap/helpers/sudo.php').read_text()
    source = '<?php\nfunction config($key) { return $GLOBALS["base"]; }\n'
    source += 'class Str { static function startsWith($s,$p) { return str_starts_with($s,$p); } }\n'
    for name, text in [('base_configuration_dir', shared), ('application_configuration_dir', shared), ('shouldChangeOwnership', sudo)]:
        source += re.search(r'function ' + name + r'\([^\n]*\).*?\n}', text, re.S).group() + '\n'
    source += '$GLOBALS["base"] = ' + json.dumps(base) + ';\n'
    source += 'try { echo json_encode([base_configuration_dir(), application_configuration_dir(), array_map("shouldChangeOwnership", json_decode(' + repr(json.dumps(paths)) + ', true))]); } catch (InvalidArgumentException $e) { exit(2); }'
    return run(['php'], input=source)


class PortabilityTest(unittest.TestCase):
    def test_default_paths(self):
        r = php_helpers(None, ['/data/coolify/applications', '/data/coolify-other', '/etc'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ['/data/coolify', '/data/coolify/applications', [True, False, False]])

    def test_custom_paths_and_permission_boundaries(self):
        r = php_helpers('/var/lib/coolify///', ['/var/lib/coolify', '/var/lib/coolify/applications', '/var/lib/coolify-other', '/var/lib', '/var/lib/coolify/../other'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), ['/var/lib/coolify', '/var/lib/coolify/applications', [True, True, False, False, False]])

    def test_invalid_paths(self):
        for path in ['', '/', '/var', '/var/lib', '../coolify', '/var/lib/../coolify', '/etc/coolify', '/var/lib/coolify;id', '/var/lib/coolify data']:
            with self.subTest(path=path):
                self.assertEqual(php_helpers(path, []).returncode, 2)

    def test_entrypoint_settings_and_rejections(self):
        for name in ['install.sh', 'upgrade.sh', 'upgrade-postgres.sh']:
            source = (ROOT / 'scripts' / name).read_text().split('# END portable configuration')[0]
            for path in ['/var/lib/coolify///', '/data/coolify']:
                env = os.environ | {'BASE_CONFIG_PATH': path}
                r = run(['bash'], input=source+'\nprintf "%s" "$BASE_CONFIG_PATH"', env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout, path.rstrip('/'))
            for path in ['/', '/var', '/var/lib', '/var/lib/../etc', '/etc/coolify', '/tmp/coolify;id']:
                r = run(['bash'], input=source, env=os.environ | {'BASE_CONFIG_PATH': path})
                self.assertNotEqual(r.returncode, 0)

    def test_compose_mounts_and_fork_image(self):
        with tempfile.TemporaryDirectory(prefix='coolify-compose-') as tmp:
            base = Path(tmp)
            (base/'source').mkdir()
            envfile = base/'source/.env'
            envfile.write_text('DB_USERNAME=coolify\nDB_PASSWORD=fixture-password\nREDIS_PASSWORD=fixture-redis\n')
            r = run(['docker', 'compose', '--env-file', str(envfile), '-f', str(ROOT/'docker-compose.yml'), '-f', str(ROOT/'docker-compose.prod.yml'), 'config', '--format', 'json'], env=os.environ | {'BASE_CONFIG_PATH': str(base), 'COOLIFY_IMAGE': 'ghcr.io/example/coolify-coreos', 'LATEST_IMAGE': '4.6.0-coreos.1'})
            self.assertEqual(r.returncode, 0, r.stderr)
            config = json.loads(r.stdout)
            self.assertEqual(config['services']['coolify']['image'], 'ghcr.io/example/coolify-coreos:4.6.0-coreos.1')
            mounts = config['services']['coolify']['volumes']
            for suffix in ['ssh', 'applications', 'databases', 'services', 'backups', 'images']:
                self.assertTrue(any(m['source'] == str(base/suffix) for m in mounts), suffix)

    def test_immutable_prerequisites_fail_without_package_manager(self):
        source = (ROOT/'scripts/install.sh').read_text()
        block = source[source.index('if all_packages_installed; then'):].split('\nstep_done')[0]
        for os_type in ['fedora-coreos', 'flatcar']:
            for available in [True, False]:
                script = 'all_packages_installed() { ' + ('true' if available else 'false') + '; }\nlog() { :; }\nOS_TYPE=' + os_type + '\n' + block
                result = run(['bash'], input=script)
                self.assertEqual(result.returncode, 0 if available else 1)
                if not available:
                    self.assertIn('Provision curl', result.stderr)

        for release in ['VARIANT_ID=coreos', 'VARIANT_ID="coreos"']:
            result = run(['grep', '-q', '^VARIANT_ID="\\?coreos"\\?$'], input=release+'\n')
            self.assertEqual(result.returncode, 0)

    def test_upgrade_preserves_path_image_and_assets(self):
        with tempfile.TemporaryDirectory(prefix='coolify-upgrade-') as tmp:
            base = Path(tmp); source = base/'source'; source.mkdir(); binpath = base/'bin'; binpath.mkdir()
            envfile = source/'.env'
            envfile.write_text('COOLIFY_IMAGE=ghcr.io/example/coolify-coreos\nCOOLIFY_SOURCE_URL=https://example.invalid/fork\nDB_PASSWORD=keep-me\n')
            commandlog = base/'commands'
            mocks = {
                'curl': '''#!/bin/bash
printf 'curl %s\\n' "$*" >> "$COMMAND_LOG"
while [ "$#" -gt 0 ]; do
 if [ "$1" = -o ]; then shift; printf '# downloaded fixture\\n' > "$1"; fi
 shift
done
''',
                'docker': '''#!/bin/bash
printf 'docker %s\\n' "$*" >> "$COMMAND_LOG"
case "$*" in
 *'config --images'*) echo "$COOLIFY_IMAGE:$LATEST_TEST_TAG" ;;
 'network inspect'*) exit 0 ;;
 'ps -a'*) echo coolify ;;
esac
''',
                'chown': '#!/bin/sh\nexit 0\n',
                'sleep': '#!/bin/sh\nexit 0\n',
                'nohup': '#!/bin/sh\nexec "$@"\n',
            }
            for name, content in mocks.items():
                p = binpath/name; p.write_text(content); p.chmod(0o755)
            env = os.environ | {'PATH': str(binpath)+':'+os.environ['PATH'], 'BASE_CONFIG_PATH': str(base), 'COMMAND_LOG': str(commandlog), 'LATEST_TEST_TAG': '4.6.0-coreos.2'}
            env.pop('COOLIFY_IMAGE', None); env.pop('COOLIFY_SOURCE_URL', None)
            r = run(['bash', str(ROOT/'scripts/upgrade.sh'), '4.6.0-coreos.2', '1.0.0', 'docker.io', 'true'], env=env, timeout=20)
            self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
            logs = list(source.glob('upgrade-*.log'))
            for _ in range(100):
                if logs and 'Upgrade completed:' in logs[0].read_text(): break
                time.sleep(0.01)
            self.assertIn('Upgrade completed:', logs[0].read_text())
            commands = commandlog.read_text()
            self.assertIn('https://example.invalid/fork/docker-compose.prod.yml', commands)
            self.assertIn('https://example.invalid/fork/scripts/upgrade-postgres.sh', commands)
            self.assertIn('ghcr.io/example/coolify-coreos:4.6.0-coreos.2', commands)
            self.assertIn(f'-v {source}:{source}', commands)
            self.assertNotIn('/data/coolify', commands)
            settings = envfile.read_text()
            for line in [f'BASE_CONFIG_PATH={base}', 'COOLIFY_IMAGE=ghcr.io/example/coolify-coreos', 'COOLIFY_SOURCE_URL=https://example.invalid/fork', 'UPGRADE_SCRIPT_URL=https://example.invalid/fork/scripts/upgrade.sh', 'DB_PASSWORD=keep-me']:
                self.assertIn(line, settings)


if __name__ == '__main__':
    unittest.main(verbosity=2)
