"""Local deployment targets. Never read identity or host overrides from a checkout."""
import json
import os
import re
from pathlib import Path

ROOT = Path(os.environ['LOCALAPPDATA']) / 'Codex' / 'cycling-testb'
CONFIG = ROOT / 'internship.local.json'
HOST_NAME = r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*'
SLUG = r'[A-Za-z0-9_][A-Za-z0-9_.-]*'


def load_settings(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        for key in ('cycling_host', 'gitlab_host'):
            if not re.fullmatch(HOST_NAME, data[key]) or data[key].endswith('.invalid'):
                raise ValueError
        if not re.fullmatch(rf'{SLUG}(?:/{SLUG})+', data['gitlab_project']):
            raise ValueError
        for key in ('developer', 'tester', 'edge_profile'):
            if not isinstance(data[key], str) or not data[key].strip() or data[key].strip() != data[key]:
                raise ValueError
        for side in ('frontend', 'backend'):
            project = data[side]
            if not re.fullmatch(SLUG, project['name']):
                raise ValueError
            for key in ('app_id', 'testb_id'):
                if not re.fullmatch(r'[1-9][0-9]*', project[key]):
                    raise ValueError
        if any(data['frontend'][field] == data['backend'][field] for field in ('name', 'app_id')):
            raise ValueError
        return data
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit(f'缺少有效的本机发布配置。请按照 config.example.json 配置 {path}。') from None


_settings = load_settings(CONFIG)
HOST = _settings['cycling_host']
ACCOUNT = _settings['developer']
TESTER = _settings['tester']
EDGE_PROFILE = _settings['edge_profile']
PROJECTS = {side: _settings[side]['name'] for side in ('frontend', 'backend')}
TESTB_IDS = {name: (_settings[side]['app_id'], _settings[side]['testb_id'])
             for side, name in PROJECTS.items()}
GITLAB_HOST = _settings['gitlab_host']
PROJECT = _settings['gitlab_project']
