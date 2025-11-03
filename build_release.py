#!/usr/bin/env python3
"""
Build a release_package/ folder containing the project ready to upload to GitHub.
Run this from the repo (PowerShell example):
    python ./scripts/build_release.py

The script copies the repository contents while excluding development artifacts.
"""
import os
import shutil
import fnmatch

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
target = os.path.join(repo_root, 'release_package')

print('Repository root:', repo_root)
print('Target release package:', target)

# Patterns and names to exclude from the release package
exclude_names = {
    '__pycache__',
    'release_package',
    '.git',
    '.venv',
    'venv',
    '.pytest_cache',
    '.mypy_cache',
    '.idea',
    '.vscode'
}
exclude_patterns = ['*.pyc', '*.pyo', '*.egg-info', '*.dist-info']

if os.path.exists(target):
    print('Removing existing release_package...')
    shutil.rmtree(target)

os.makedirs(target, exist_ok=True)

# Copy files and directories from repo_root -> target
for root, dirs, files in os.walk(repo_root):
    # compute relative path from repo root
    rel = os.path.relpath(root, repo_root)
    # skip the target folder itself if encountered
    if rel == 'release_package' or rel.startswith('release_package' + os.sep):
        continue
    # decide destination directory
    dest_dir = os.path.join(target, '' if rel == '.' else rel)
    # filter dirs in-place to skip excluded names
    dirs[:] = [d for d in dirs if d not in exclude_names and not any(fnmatch.fnmatch(d, pat) for pat in exclude_patterns)]
    # create dest directory
    os.makedirs(dest_dir, exist_ok=True)
    # copy files
    for f in files:
        # skip excluded names and patterns
        if f in exclude_names:
            continue
        if any(fnmatch.fnmatch(f, pat) for pat in exclude_patterns):
            continue
        src_path = os.path.join(root, f)
        rel_target_path = os.path.join(dest_dir, f)
        try:
            shutil.copy2(src_path, rel_target_path)
        except Exception as e:
            print('Warning: failed to copy', src_path, '->', rel_target_path, ':', e)

print('Release package created at:', target)
print('You can now upload the folder `release_package/` to GitHub or zip it for distribution.')
