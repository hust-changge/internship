"""Plan or publish a single teacher-community release tag on GitLab."""
import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

from release_settings import GITLAB_HOST, PROJECT

ORIGINS = {
    f'https://{GITLAB_HOST}/{PROJECT}',
    f'git@{GITLAB_HOST}:{PROJECT}',
    f'ssh://git@{GITLAB_HOST}/{PROJECT}',
}
# Some older releases used a three-digit day, e.g. 202611010 for November 10.
RELEASE = re.compile(r'tag-(?:prod-)?community-update-([0-9]{6})0?([0-9]{2})(?:-([0-9]+))?')


def git(repo, *args):
    try:
        result = subprocess.run(
            ['git', '-C', str(repo), *args], capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=45, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f'Git 操作 {args[0]} 失败，请核对仓库、网络或 GitLab 权限。') from exc
    return result.stdout.strip()


def verify_origin(repo):
    for flags in [(), ('--push',)]:
        urls = git(repo, 'remote', 'get-url', *flags, '--all', 'origin').splitlines()
        if len(urls) != 1 or urls[0].removesuffix('.git') not in ORIGINS:
            raise RuntimeError('origin 的读取和推送地址必须唯一且指向教师社区 GitLab 仓库。')


def current_head(repo):
    branch = git(repo, 'branch', '--show-current')
    if not branch:
        raise RuntimeError('当前未检出分支。')
    return branch, git(repo, 'rev-parse', '--verify', 'HEAD^{commit}')


def remote_releases(repo):
    verify_origin(repo)
    refs = {}
    for line in git(repo, 'ls-remote', '--tags', 'origin').splitlines():
        oid, ref = line.split('\t')
        refs[ref.removeprefix('refs/tags/')] = oid
    releases = []
    for tag, oid in refs.items():
        match = RELEASE.fullmatch(tag)
        if not match:
            continue
        month, day, suffix = match.groups()
        when = date.fromisoformat(month + day)
        # For annotated tags, compare the peeled commit, not the tag object.
        releases.append((when, int(suffix or 0), tag, refs.get(tag + '^{}', oid)))
    releases.sort(reverse=True)
    if not releases:
        raise RuntimeError('GitLab 没有可用的教师社区回滚标签。')
    return releases


def choose_tags(releases, commit, today):
    when, seq, tag, latest_commit = releases[0]
    existing = latest_commit == commit
    index = 1 if existing else 0
    if len(releases) <= index:
        raise RuntimeError('缺少次新回滚标签。')
    if len(releases) > index + 1 and releases[index][:2] == releases[index + 1][:2]:
        raise RuntimeError('同一日期和序号有多个回滚标签。')
    if when > today or (existing and releases[1][:2] == (when, seq)):
        raise RuntimeError('最新标签的日期或顺序异常，请核对 GitLab。')
    if not existing:
        tag = 'tag-community-update-' + today.strftime('%Y%m%d')
        if when == today:
            tag += f'-{seq + 1}'
    rollback, previous = releases[index][2:]
    if previous == commit:
        raise RuntimeError('发布和回滚标签指向同一提交。')
    return dict(tag=tag, rollback=rollback, rollback_commit=previous, existing=existing)


def release_plan(repo, create=False):
    """Return the branch and release pair. existing refers to the state before this call."""
    branch, commit = current_head(repo)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    plan = choose_tags(remote_releases(repo), commit, today)
    if current_head(repo) != (branch, commit):
        raise RuntimeError('分支或提交已变化，请重新预览。')
    if create and not plan['existing']:
        tag = plan['tag']
        verify_origin(repo)
        # An explicit object-to-tag refspec never moves a branch or overwrites an existing tag.
        try:
            git(repo, '-c', 'remote.origin.mirror=false', 'push', '--no-follow-tags',
                '--recurse-submodules=no', 'origin', f'{commit}:refs/tags/{tag}')
        except RuntimeError:
            # A concurrent publisher or a lost response may already have created this tag.
            pass
        verified = choose_tags(remote_releases(repo), commit, today)
        if verified != dict(plan, existing=True):
            raise RuntimeError(f'无法确认发布标签 {tag} 和回滚版本，请核对 GitLab，避免重复打标签。')
    return dict(branch=branch, commit=commit, **plan)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--repo', default='.', help='教师社区 Git 仓库路径')
    parser.add_argument('--create', action='store_true', help='创建并核验远端标签，默认仅预览')
    args = parser.parse_args()
    try:
        print(json.dumps(release_plan(args.repo, args.create), ensure_ascii=False))
    except (RuntimeError, ValueError) as error:
        sys.exit(str(error))
