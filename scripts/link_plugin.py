#!/usr/bin/env python3
"""Register this plugin directory as a DSH profile bundle (fallback installer).

Does exactly three things, all idempotent, with --dry-run:
  1. profile package.json: add "dsh-ontbreed-v2": "link:<repo>"
  2. profile cordis.patch.yml: append the insert block if absent
  3. profile node_modules/dsh-ontbreed-v2: directory junction to <repo>

Usage:
  python scripts/link_plugin.py --repo C:/opt/ontbreed-v2-plugin [--profile desktop]
  python scripts/link_plugin.py --repo ... --dry-run
  python scripts/link_plugin.py --repo ... --unlink

This is a fallback: prefer `plugin_manager action=install_bundle target=link:<repo>`.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

INSERT = """# ── OntBreeding v2 (added by scripts/link_plugin.py) ─────────────────
- insert:
    - id: ontbreed-v2
      name: 'dsh-ontbreed-v2'
      config: {}
"""


def merge_patch(text, insert):
    """Correctly merge the ontbreed insert into an existing cordis.patch.yml array.

    Historical bug: appending `- insert:` after the template's empty-flow-array
    `[]` produced invalid YAML (`[]` followed by a block sequence). Here a lone
    `[]` placeholder is removed so the comments/placeholder become a valid array;
    a document that already holds a valid sequence keeps its items and gains one
    more item. Callers must check for `id: ontbreed-v2` first (idempotent).
    """
    kept = [ln for ln in text.splitlines() if ln.strip() != '[]']
    body = '\n'.join(kept).rstrip('\n')
    if body.strip() == '':
        return insert
    return body + '\n' + insert


def profile_dir(name):
    base = os.environ.get('DSH_HOME') or os.path.join(os.path.expanduser('~'), '.dsh')
    return os.path.join(base, 'profiles', name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--profile', default='desktop')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--unlink', action='store_true')
    ap.add_argument('--with-cordis-patch', action='store_true',
                    help='also append the insert block (usually unnecessary: '
                         'the profile bundle registration already mounts the plugin)')
    a = ap.parse_args()

    repo = os.path.abspath(a.repo.replace('\\', '/'))
    if not os.path.isfile(os.path.join(repo, 'package.json')):
        sys.exit('not a plugin dir (no package.json): ' + repo)
    prof = profile_dir(a.profile)
    if not os.path.isdir(prof):
        sys.exit('profile not found: %s (run DSH once, or pass --profile web)' % prof)

    pkg_path = os.path.join(prof, 'package.json')
    patch_path = os.path.join(prof, 'cordis.patch.yml')
    link_path = os.path.join(prof, 'node_modules', 'dsh-ontbreed-v2')

    changes = []

    if a.unlink:
        if os.path.islink(link_path) or os.path.isdir(link_path):
            changes.append('remove junction %s' % link_path)
            if not a.dry_run:
                if os.path.islink(link_path):
                    os.remove(link_path)
                else:
                    shutil.rmtree(link_path, ignore_errors=True)
        print('\n'.join(changes) or 'nothing to remove')
        print('also remove the dependency entry and cordis block by hand if desired')
        return

    # 1. package.json dependency
    pkg = {'dependencies': {}}
    if os.path.exists(pkg_path):
        with open(pkg_path, encoding='utf-8') as f:
            pkg = json.load(f)
    deps = pkg.setdefault('dependencies', {})
    want = 'link:' + repo.replace('\\', '/')
    if deps.get('dsh-ontbreed-v2') != want:
        changes.append('package.json: dsh-ontbreed-v2 -> %s' % want)
        deps['dsh-ontbreed-v2'] = want
        if not a.dry_run:
            with open(pkg_path, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(pkg, f, ensure_ascii=False, indent=2)
                f.write('\n')

    # 2. cordis patch insert block (opt-in: double registration is worse than none)
    if a.with_cordis_patch:
        text = ''
        if os.path.exists(patch_path):
            with open(patch_path, encoding='utf-8') as f:
                text = f.read()
        if "id: ontbreed-v2" not in text:
            new_text = merge_patch(text, INSERT)
            if new_text != text:
                changes.append('cordis.patch.yml: merge ontbreed-v2 insert (empty-array safe)')
                if not a.dry_run:
                    with open(patch_path, 'w', encoding='utf-8', newline='\n') as f:
                        f.write(new_text)

    # 3. node_modules junction
    if not os.path.isdir(link_path):
        changes.append('junction %s -> %s' % (link_path, repo))
        if not a.dry_run:
            os.makedirs(os.path.dirname(link_path), exist_ok=True)
            if os.name == 'nt':
                subprocess.run(['cmd', '/c', 'mklink', '/J', link_path, repo],
                               check=True, capture_output=True)
            else:
                os.symlink(repo, link_path, target_is_directory=True)

    print('\n'.join(changes) if changes else 'already linked; nothing to do')
    print('\nnext: restart DSH, then look for "OntBreeding v2" in the sidebar')


if __name__ == '__main__':
    main()
