"""Prepare a joint Cycling release order in personal Edge. Use --submit to send it for approval."""
import argparse
import json
import msvcrt
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from cycling import (ACCOUNT, HOST, PROJECTS, ROOT, connect_edge, invoke, one, save, ui, wait_for, walk)
from comtypes import COMError
from release_settings import TESTER
from release_tags import release_plan

ORDER = '/ticket/initiate/release_work_order'
APP, TAG, BACK, DEV, QA = [x + '（必选）' for x in ('应用', 'Tag', '回滚Tag', '开发工程师', '测试工程师')]
DATE = '选择日期'
RADIOS = ('可以同时上线', '正常更新')
CHINA = timezone(timedelta(hours=8))
SUBMITTED = '生产上线工单已提交'
SUCCESS = (r'^\s*(?:(?:上线申请(?:工单)?|工单)?(?:发起|提交|创建|申请)成功'
           r'|(?:提交|发起|创建)(?:工单|上线申请)成功|(?:上线申请|工单)已(?:成功)?提交)[！!。]?\s*$')


def route(w):
    url = urlparse(w.EditControl(ClassName='OmniboxViewViews').GetValuePattern().Value)
    if url.scheme != 'https' or url.netloc != HOST or url.path != '/':
        raise RuntimeError('请在个人 Edge 打开 Cycling。')
    return url.fragment.split('?')[0].rstrip('/')


def guard(w, doc):
    page = route(w)
    if not doc.MenuItemControl(RegexName='^' + re.escape(ACCOUNT) + r'(?:\s|$)').Exists(5):
        raise RuntimeError('请使用指定的 Cycling 账号登录。')
    return page


def open_form(w, doc):
    page = guard(w, doc)
    if page != ORDER:
        if doc.WindowControl(ClassName='el-dialog').Exists(.2) or page.startswith('/ticket/initiate/'):
            raise RuntimeError('检测到其他表单，请先保留已有草稿并在新标签页打开 Cycling。')
        if not page.startswith('/ticket/'):
            invoke(doc.MenuItemControl(Name='工单中心'))
        tab = doc.TabItemControl(AutomationId='tab-Initiate')
        if not tab.Exists(10) or '发起' not in tab.Name:
            raise RuntimeError('未找到工单中心的发起选项卡。')
        if 'is-active' not in tab.ClassName:
            tab.GetSelectionItemPattern().Select()
        title = doc.TextControl(RegexName=r'^上线申请与办理\s*$')
        if not title.Exists(10) or not guard(w, doc).startswith('/ticket/'):
            raise RuntimeError('未找到上线申请与办理。')
        tile = title
        for _ in range(4):
            if tile.GetPattern(ui.PatternId.InvokePattern):
                invoke(tile)
                break
            tile = tile.GetParentControl()
        wait_for(lambda: route(w) == ORDER, '进入上线申请与办理')
    form = doc.GroupControl(ClassName='el-form el-form--label-top')
    if not form.EditControl(Name='主题、标题').Exists(10) or guard(w, doc) != ORDER:
        raise RuntimeError('请核对上线申请页面。')
    return form


def rows(form):
    return [c for c in walk(form) if 'project-row' in c.ClassName.split()]


def value(field):
    return field.GetValuePattern().Value


def check(field, expected, final=False):
    actual = value(field)
    if actual != expected and (actual or final):
        raise RuntimeError(f'{field.Name} 与预期不符，保留当前工单。')


def check_fields(form, texts, columns, final=False):
    for name, text in texts.items():
        check(form.EditControl(Name=name), text, final)
    selected = {c.Name for c in walk(form) if c.ControlTypeName == 'RadioButtonControl'
                and c.GetSelectionItemPattern().IsSelected}
    if selected.difference(RADIOS) or (final and selected != set(RADIOS)):
        raise RuntimeError('上线顺序或发版类型不符。')
    projects = rows(form)
    if len(projects) not in ((2,) if final else (1, 2)):
        raise RuntimeError('工单项目行数异常，请核对。')
    names = [value(r.EditControl(Name=APP)) for r in projects]
    missing = [p for p in PROJECTS.values() if p not in names]
    if len(missing) + sum(bool(n) for n in names) != 2:
        raise RuntimeError('存在重复或不属于教师社区的项目。')
    order = [n or missing.pop(0) for n in names] + missing
    for row, project in zip(projects, order):
        for name, expected in {APP: project, **columns}.items():
            field = row.EditControl(Name=name)
            check(field, expected, final)
            if final and not field.GetValuePattern().IsReadOnly:
                raise RuntimeError(f'{name} 仍处于搜索状态。')
    for c in walk(form):
        if c.ControlTypeName == 'EditControl' and c.Name not in (APP, *columns, *texts) and value(c):
            raise RuntimeError('可选项已有内容，请核对原工单。')
    return order


def dropdown_open(field):
    return 'is-focus' in field.GetParentControl().ClassName.split()


def choose(doc, row, name, desired, tags):
    field = row.EditControl(Name=name)
    check(field, desired)
    if value(field) == desired and not dropdown_open(field):
        return
    if not dropdown_open(field):
        select = field.GetParentControl().GetParentControl()
        if 'el-select' not in select.ClassName.split():
            raise RuntimeError('无法识别下拉框 ' + name)
        invoke(select)
        time.sleep(.7)
    if name not in (TAG, BACK) and not field.GetValuePattern().IsReadOnly:
        field.GetValuePattern().SetValue(desired)
    time.sleep(.8)
    for attempt in range(3):
        try:
            option = doc.ListItemControl(Name=desired)
            if not option.Exists(8) or 'el-select-dropdown__item' not in option.ClassName or 'is-disabled' in option.ClassName:
                raise RuntimeError('未找到可选项 ' + desired)
            if name in (TAG, BACK):
                first = [c.Name for c in option.GetParentControl().GetChildren()[:2]]
                if first != tags:
                    raise RuntimeError(f'Cycling 的最新及次新版本与 GitLab 不符：{first}')
            if not dropdown_open(field):
                raise RuntimeError('下拉框已关闭，请核对 ' + name)
            invoke(option)
            break
        except COMError:
            # Element UI can replace the options asynchronously during filtering.
            time.sleep(.6)
            if not dropdown_open(field) and value(field) == desired:
                return
            if attempt == 2:
                raise
    wait_for(lambda: not dropdown_open(field) and value(field) == desired, name + ' 选中 ' + desired, 6)
    time.sleep(.4)


def submission_notice(doc):
    notice = doc.TextControl(RegexName=SUCCESS)
    if notice.Exists(.2) and not notice.IsOffscreen:
        return notice.Name.strip()
    return ''


def submit_order(w, doc, form, record, result):
    button = one((c for c in walk(form) if c.ControlTypeName == 'ButtonControl'
                  and c.Name == '提交' and 'el-button--primary' in c.ClassName.split()), '上线工单提交按钮')
    if not button.IsEnabled or 'is-disabled' in button.ClassName or 'is-loading' in button.ClassName:
        raise RuntimeError('上线工单提交按钮不可用。')
    if submission_notice(doc) or doc.WindowControl(ClassName='el-dialog').Exists(.2):
        raise RuntimeError('页面存在其他提交提示或弹窗，已保留表单。')
    now = datetime.now(CHINA)
    if guard(w, doc) != ORDER or result['date'] != now.date().isoformat():
        raise RuntimeError('工单页面或上线日期已改变，未提交。')

    # Persist intent before the only irreversible click. A timeout is not a reason to click again.
    result.update(status='提交结果待核实', attempted_at=now.isoformat(timespec='seconds'))
    save(record, result)
    try:
        invoke(button)

        def acknowledgement():
            page = route(w)
            if not page.startswith('/ticket/'):
                raise RuntimeError('已离开工单中心。')
            return submission_notice(doc)

        notice = wait_for(acknowledgement, 'Cycling 工单提交回执', 15)
        result.update(status=SUBMITTED, receipt=notice)
        save(record, result)
        return result
    except Exception as exc:
        raise RuntimeError(f"提交结果待核实，请按主题和标签 {result['tag']} 在工单中心查重，不要重复提交。") from exc


def fill(args):
    plan = release_plan(args.repo)
    if not plan['existing']:
        raise RuntimeError('当前提交尚未对应 GitLab 最新标签，请先核对发布计划。')
    record = ROOT / ('production-' + plan['tag'] + '.json')
    if args.submit and record.exists():
        prior = json.loads(record.read_text(encoding='utf-8'))
        if prior.get('status') == SUBMITTED and all(prior.get(k) == plan[k] for k in ('tag', 'commit', 'rollback')):
            return dict(prior, already_submitted=True)
        raise RuntimeError(f"标签 {plan['tag']} 已有提交记录，需先核实工单中心，未重复提交。")
    today = datetime.now(CHINA).date().isoformat()
    texts = {'主题、标题': args.subject, '请描述功能': args.features,
             '请列出影响的功能模块': args.impact, '请列出风险点': args.risk, DATE: today}
    columns = {TAG: plan['tag'], BACK: plan['rollback'], DEV: ACCOUNT, QA: TESTER}
    w, doc = connect_edge()
    form = open_form(w, doc)
    order = check_fields(form, texts, columns)
    for index, project in enumerate(order):
        if guard(w, doc) != ORDER:
            raise RuntimeError('当前页面已切换。')
        projects = rows(form)
        if index == 1 and len(projects) == 1:
            add = one((c for c in walk(projects[0]) if c.ControlTypeName == 'ButtonControl'
                       and c.Name == '\uf067' and 'el-button--text' in c.ClassName), '添加项目')
            invoke(add)
            wait_for(lambda: len(rows(form)) == 2, '添加第二个项目')
            projects = rows(form)
        if len(projects) > 2:
            raise RuntimeError('出现额外的项目行。')
        for name, desired in {APP: project, **columns}.items():
            if route(w) != ORDER:
                raise RuntimeError('已离开工单。')
            choose(doc, projects[index], name, desired, [plan['tag'], plan['rollback']])
    for name in RADIOS:
        radio = form.RadioButtonControl(Name=name)
        if not radio.GetSelectionItemPattern().IsSelected:
            invoke(radio)
            wait_for(lambda: radio.GetSelectionItemPattern().IsSelected, name, 4)
    for name, text in texts.items():
        field = form.EditControl(Name=name)
        check(field, text)
        if not value(field):
            field.GetValuePattern().SetValue(text)
            if name == DATE:
                form.EditControl(Name='主题、标题').SetFocus()
            wait_for(lambda: value(field) == text, name, 5)
    time.sleep(.7)
    if guard(w, doc) != ORDER or release_plan(args.repo) != plan:
        raise RuntimeError('工单页面或 GitLab 版本发生变化，请重新核对。')
    check_fields(form, texts, columns, final=True)
    errors = [c.Name for c in walk(form) if 'el-form-item__error' in c.ClassName]
    if errors:
        raise RuntimeError('表单校验失败，请检查页面。')
    result = dict(status='已填好，未提交', projects=order, date=today, subject=args.subject,
                  developer=ACCOUNT, tester=TESTER, choices=RADIOS, **plan)
    if args.submit:
        return submit_order(w, doc, form, record, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--repo', default='.')
    parser.add_argument('--submit', action='store_true', help='核对后提交一张生产上线工单，默认仅填表')
    for arg in ('subject', 'features', 'impact', 'risk'):
        parser.add_argument('--' + arg, required=True, type=str.strip)
    args = parser.parse_args()
    if not all((args.repo, args.subject, args.features, args.impact, args.risk)):
        parser.error('请填写完整的本次变更说明。')
    ui.SetGlobalSearchTimeout(6)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'running.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        print(json.dumps(fill(args), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.exit(f'{type(exc).__name__}: {exc}')
