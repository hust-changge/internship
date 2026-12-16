"""Cycling testb release runner for the signed-in, personal Microsoft Edge window."""
import argparse
import ctypes
import json
import msvcrt
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from release_settings import ACCOUNT, EDGE_PROFILE, HOST, PROJECTS, ROOT, TESTB_IDS

sys.path.insert(0, str(ROOT / "runtime"))
import uiautomation as ui

ENV = "testb"
BRANCH = "test"


def one(items, label):
    found = list(items)
    if len(found) != 1:
        raise RuntimeError(f"{label} 匹配到 {len(found)} 项，需要唯一匹配。")
    return found[0]


def walk(ctrl):
    yield ctrl
    for child in ctrl.GetChildren():
        yield from walk(child)


def wait_for(read, label, timeout=18):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise RuntimeError('等待超时：' + label)
        time.sleep(.4)


def invoke(ctrl):
    action = ctrl.GetPattern(ui.PatternId.InvokePattern)
    if not action or not ctrl.IsEnabled:
        raise RuntimeError('操作暂不可用：' + ctrl.Name)
    action.Invoke()


def edge_windows():
    handles = []
    user32 = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(hwnd, data):
        if user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            if 'Cycling' in title.value and '个人' in title.value and 'Edge' in title.value:
                handles.append(hwnd)
        return True

    user32.EnumWindows(collect, 0)
    return handles


def verify_profile():
    state = Path(os.environ['LOCALAPPDATA']) / 'Microsoft/Edge/User Data/Local State'
    profiles = json.loads(state.read_text(encoding='utf-8'))['profile']['info_cache']
    directory = one(profiles, '个人 Edge 配置')
    profile = profiles[directory]
    if profile.get('edge_account_first_name') != EDGE_PROFILE:
        raise RuntimeError('Edge 个人资料与指定账号不符。')

    return directory


def connect_edge():
    directory = verify_profile()
    handles = edge_windows()
    if not handles:
        edge = Path(os.environ['ProgramFiles(x86)']) / 'Microsoft/Edge/Application/msedge.exe'
        subprocess.Popen([str(edge), '--profile-directory=' + directory, 'https://' + HOST + '/#/cicd/worktable/'])
        handles = wait_for(edge_windows, '请在个人 Edge 登录 Cycling 并进入工作台')
    hwnd = one(handles, '个人 Edge 的 Cycling 窗口')
    if ctypes.windll.user32.IsIconic(hwnd):
        ctypes.windll.user32.ShowWindowAsync(hwnd, 9)
        time.sleep(.6)
    w = ui.ControlFromHandle(hwnd)
    if w.ButtonControl(ClassName='EdgeAvatarToolbarButton').Name != '个人 个人资料':
        raise RuntimeError('请切回已配置的个人 Edge 窗口。')
    doc = w.DocumentControl(Name='Cycling')
    if not doc.Exists(12):
        raise RuntimeError('请在个人 Edge 登录 Cycling。')
    return w, doc


def connect():
    w, doc = connect_edge()
    if not doc.EditControl(Name='应用').Exists(10):
        raise RuntimeError('请在个人 Edge 登录 Cycling 并打开发布中心的工作台。')
    url_of(w)
    return w, doc


def url_of(w):
    value = w.EditControl(ClassName='OmniboxViewViews').GetValuePattern().Value
    url = urlparse(value)
    if (url.scheme != 'https' or url.netloc != HOST or url.path != '/'
            or url.fragment.split('?')[0].rstrip('/') != '/cicd/worktable'):
        raise RuntimeError('请在个人 Edge 打开已登录的 Cycling 工作台。')
    return value


def guard(w, doc, project):
    url = url_of(w)
    if not doc.MenuItemControl(RegexName='^' + re.escape(ACCOUNT) + r'(?:\s|$)').Exists(1):
        raise RuntimeError('请确认 Cycling 已使用指定账户登录。')
    query = parse_qs(urlparse(url).fragment.partition('?')[2])
    app_id, env_id = TESTB_IDS[project]
    if query.get('application') != [app_id] or query.get('application_env') != [env_id]:
        raise RuntimeError(f'工作台链接与 {project}.{ENV} 不符。')
    current = doc.EditControl(Name='应用').GetValuePattern().Value
    selected = doc.HyperlinkControl(Name=' '+ENV)
    if current != project or 'is-disabled' not in selected.ClassName or 'el-link--primary' not in selected.ClassName:
        raise RuntimeError('当前项目或环境不匹配 '+project+'.'+ENV)
    return url


def select_project(w, doc, project):
    url_of(w)
    if doc.WindowControl(ClassName='el-dialog').Exists(.2):
        raise RuntimeError('工作台有尚未处理的弹窗。请保留或处理原有草稿后继续。')

    app = doc.EditControl(Name='应用')
    env = doc.HyperlinkControl(Name=' '+ENV)
    if app.GetValuePattern().Value != project or 'is-disabled' not in env.ClassName:
        shortcut = doc.HyperlinkControl(Name=project+'.'+ENV)
        if shortcut.Exists(.4):
            invoke(shortcut)
        else:
            if app.GetValuePattern().Value != project:
                invoke(app.GetParentControl().GetParentControl())
                invoke(doc.ListItemControl(Name=project))
                wait_for(lambda: app.GetValuePattern().Value == project, '选择应用')
                time.sleep(.7)
            target = doc.HyperlinkControl(Name=' '+ENV)
            if 'is-disabled' not in target.ClassName:
                invoke(target)
        time.sleep(.8)
    guard(w, doc, project)
    invoke(doc.ButtonControl(Name='刷新', foundIndex=1))
    time.sleep(.8)
    guard(w, doc, project)


def tasks(doc):
    listing = doc.GroupControl(ClassName='wt-task-list')
    if not listing.Exists(2):
        return []
    result = []
    for row in listing.GetChildren():
        if 'task' not in row.ClassName.split():
            continue
        parts = [c.Name for c in walk(row) if c.ControlTypeName == 'TextControl' and c.Name]
        if len(parts) < 5 or not re.fullmatch(r'ID\.\d+', parts[1]):
            if not result:
                raise RuntimeError('最新任务结构发生变化，请核对任务记录。')
            continue
        result.append(dict(id=parts[1][3:], status=parts[0], author=parts[2].split(' 发起于')[0],
                           version=parts[3].removeprefix('版本：'), description=parts[4].removeprefix('描述：')))
    return result


def selected_task(w, doc, project, task):
    url = guard(w, doc, project)
    if parse_qs(urlparse(url).fragment.partition('?')[2]).get('task') != [task['id']]:
        row = doc.TextControl(Name='ID.'+task['id']).GetParentControl().GetParentControl()
        if 'task' not in row.ClassName.split():
            raise RuntimeError('未找到对应任务行。')
        invoke(row)
        time.sleep(.6)
    url = guard(w, doc, project)
    if parse_qs(urlparse(url).fragment.partition('?')[2]).get('task') != [task['id']]:
        raise RuntimeError('工作台链接中的任务 ID 不匹配。')
    task['url'] = url
    return task


def controls(dialog):
    label = dialog.TextControl(Name='描述')
    field = label.GetParentControl().GetNextSiblingControl().EditControl(ClassName='el-textarea__inner')
    return dialog.RadioButtonControl(Name='正常更新'), field, dialog.EditControl(Name='请选择版本（Tag或分支）')


def check_form(w, doc, project, description):
    guard(w, doc, project)
    dialog = doc.WindowControl(Name=project+'.'+ENV, ClassName='el-dialog')
    normal, field, version = controls(dialog)
    if (not normal.GetSelectionItemPattern().IsSelected or field.GetValuePattern().Value != description
            or version.GetValuePattern().Value != '分支：'+BRANCH):
        raise RuntimeError('正常更新、描述或分支未通过核对，已停止提交。')
    return dialog


def prepare(w, doc, project, description):
    guard(w, doc, project)
    dialog = doc.WindowControl(Name=project+'.'+ENV, ClassName='el-dialog')
    if not dialog.Exists(.3):
        invoke(doc.ButtonControl(Name='创建任务'))
        if not dialog.Exists(12):
            raise RuntimeError('请检查创建任务弹窗。')
        time.sleep(.6)
    normal, field, version = controls(dialog)
    if field.GetValuePattern().Value not in ('', description):
        raise RuntimeError('检测到其他描述，请先处理已有草稿。')
    if not normal.GetSelectionItemPattern().IsSelected:
        invoke(normal)
    if field.GetValuePattern().Value != description:
        field.GetValuePattern().SetValue(description)
    if version.GetValuePattern().Value != '分支：'+BRANCH:
        invoke(version.GetParentControl().GetParentControl())
        option = doc.ListItemControl(Name='分支：'+BRANCH)
        if not option.Exists(10) or 'el-select-dropdown__item' not in option.ClassName:
            raise RuntimeError('没有找到可用的 test 分支。')
        invoke(option)
        time.sleep(.5)
    return check_form(w, doc, project, description)


def log_summary(doc):
    tab = doc.TabItemControl(Name='部署日志')
    if 'is-active' not in tab.ClassName:
        tab.GetSelectionItemPattern().Select()
    pane = doc.PaneControl(Name='部署日志')

    def read():
        logs = '\n'.join(c.Name for c in walk(pane) if c.ControlTypeName == 'TextControl')
        return logs if '[Pipeline]' in logs or 'Finished:' in logs else ''

    logs = wait_for(read, '加载本次部署日志', 15)
    # The first checkout belongs to the CI pipeline. Only report the application's test ref.
    revisions = re.findall(r'Checking out Revision ([0-9a-f]{40}) \((?:refs/remotes/)?origin/test\)', logs)
    phases = re.findall(r'^\[Pipeline\] \{ \(([^()\r\n]{1,40})\)', logs, re.M)
    summary = {}
    if revisions:
        summary['commit'] = revisions[-1]
    if phases:
        summary['stage'] = phases[-1]
    if 'Finished: SUCCESS' in logs:
        summary['build'] = 'SUCCESS'
    elif 'Finished: FAILURE' in logs:
        summary['build'] = 'FAILURE'
    return summary


def save(file, state):
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(file)


def recover(w, doc, project, state, file):
    def match():
        guard(w, doc, project)
        rows = [t for t in tasks(doc) if int(t['id']) > state['before'] and t['author'] == ACCOUNT
                and t['version'] == BRANCH and t['description'] == state['description']]
        return one(rows, '本次新任务') if rows else None

    task = wait_for(match, '未能确认新任务，保留提交记录，请检查任务记录后用同一 run 查询', 25)
    state['id'] = task['id']
    save(file, state)
    return selected_task(w, doc, project, task)


def run(args):
    project = PROJECTS[args.side]
    file = ROOT / (args.run+'-'+args.side+'.json') if args.run else None
    state = json.loads(file.read_text(encoding='utf-8')) if file and file.exists() else None
    if args.action == 'status' and not state:
        raise RuntimeError('没有该批次的提交记录。')
    if state and args.description and state['description'] != args.description:
        raise RuntimeError('该批次已有不同的发布描述，请核对批次。')
    w, doc = connect()
    select_project(w, doc, project)
    recent = tasks(doc)
    if not recent:
        raise RuntimeError('没有读取到任务列表。')
    if args.action == 'latest':
        return recent[0]
    if state:
        if 'id' not in state:
            return recover(w, doc, project, state, file)
        task = one((t for t in recent if t['id'] == state['id'] and t['author'] == ACCOUNT and t['version'] == BRANCH
                    and t['description'] == state['description']), '已记录任务')
        selected_task(w, doc, project, task)
        if args.log:
            summary = log_summary(doc)
            if guard(w, doc, project) != task['url']:
                raise RuntimeError('任务已切换，重新核对日志。')
            task.update(summary)
        return task

    if recent[0]['status'] not in ('完成', '失败', '发布/部署失败', '已取消', '已终止'):
        raise RuntimeError('请核对现有任务 '+recent[0]['id']+' '+recent[0]['status'])
    dialog = prepare(w, doc, project, args.description)
    if args.action == 'preview':
        invoke(dialog.ButtonControl(Name='取消'))
        return dict(status='预览完成', version=BRANCH, description=args.description)
    print(project, ENV, BRANCH, args.description, flush=True)
    dialog = check_form(w, doc, project, args.description)
    button = dialog.ButtonControl(Name='提交并启动')
    if not button.Exists(2) or not button.IsEnabled:
        raise RuntimeError('提交并启动按钮不可用。')
    if tasks(doc)[:1] != recent[:1]:
        raise RuntimeError('填写期间最新任务发生变化，暂停提交，请重新核对。')
    check_form(w, doc, project, args.description)
    # Save before the one write. Even a lost response must not trigger a second submission.
    state = dict(description=args.description, before=max(int(t['id']) for t in recent))
    save(file, state)
    invoke(button)
    time.sleep(1)
    return recover(w, doc, project, state, file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['latest', 'preview', 'publish', 'status'],
                        help='publish 提交并启动，确认新任务后立即返回。按需用 status 查询部署进度。')
    parser.add_argument('side', choices=PROJECTS)
    parser.add_argument('--description')
    parser.add_argument('--run')
    parser.add_argument('--log', action='store_true', help='读取当前任务的代码提交号和构建阶段')
    args = parser.parse_args()
    if args.log and args.action != 'status':
        parser.error('--log 仅用于 status 查询')
    if args.action in ('publish', 'status'):
        if not re.fullmatch(r'[0-9A-Za-z_-]{1,64}', args.run or ''):
            parser.error('需要指定 --run 批次标识')
    elif args.run:
        parser.error('只有 publish 和 status 需要指定批次')
    if args.action in ('publish', 'preview') and not (args.description or '').strip():
        parser.error('需要提供本次实际改动描述')
    ui.SetGlobalSearchTimeout(6)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'running.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        result = run(args)
    print(json.dumps(dict(project=PROJECTS[args.side], environment=ENV, **result), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.exit(f'{type(exc).__name__}: {exc}')
