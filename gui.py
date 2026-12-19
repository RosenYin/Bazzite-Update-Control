"""Ordinary-user GUI. Admin code is isolated from GUI and system inputs."""
import sys
import re
import platform
import html

TITLE='Bazzite 系统更新控制'
ZEN='/usr/bin/zenity'
MODE=BASE/'mode.json'
STATE=BASE/'state.json'
PROMPTS={
'compat':('启用兼容模式','每次开机使用临时标记，让游戏模式跳过 OS 查询。手动检查也会显示最新。不能拦截安装或更新 App。已有的「应用」不会立即消失。'),
'strict':('启用严格模式（实验）','临时覆盖游戏模式的系统更新入口，拦截检查和安装。每次开机重新应用，直到你关闭此模式。未实机验证，可能导致 Steam 报错。不影响独立更新 App。'),
'game-off':('恢复游戏模式检测','移除本工具的开机服务和能确认归属的标记或挂载。Steam 下次检测可能恢复「应用」。'),
'app-trial':('仅本次开机防误触','阻止更新 App 启动手动更新服务（uupd-manual.service），重启失效。可能连带阻止该 App 的 Flatpak 等更新，App 可能报错或误报成功。'),
'app-on':('持续开启 App 防误触','阻止更新 App 启动手动更新服务（uupd-manual.service），重启后仍有效。建议先试用，若已试用请先解除。也会影响通过此服务更新的其他模块。'),
'app-off':('解除 App 防误触','仅移除本工具建立的服务屏蔽。之后点击更新 App 可能直接开始更新。'),
'pause':('暂停后台计时器','暂停 uupd、rpm-ostree 和 bootc 的自动更新计时器，并记录原有状态。不阻止手动更新或 Steam 主动检测。'),
'resume':('恢复后台计时器','只恢复本工具暂停的项目。原来运行的计时器可能立即触发更新。'),
'pin':('固定当前部署','保留当前系统作为回退选项。会占用磁盘空间，不会锁住更新或备份个人文件。'),
'unpin':('解除所选部署的固定','后续更新可以清理此部署。请核对版本和部署编号。'),
'cancel':('尝试取消本次系统升级','仅支持明确识别的更新 App 系统升级。停止手动更新服务，再取消同一事务。不会撤销其他模块已完成的更改。'),
'discard':('移除待启动部署','将删除所选待启动部署，包括其中的分层或配置变更。此操作不可撤销，不是普通的清缓存。'),
'restore':('撤销本工具的保护设置','移除工具的游戏模式保护、服务屏蔽和计时器修改。原先运行的计时器可能立即触发更新。保留 Pin、所有部署及外部标记。')}


def steam_session():
    """Use only the newest check in the last logged Steam session, never older counts."""
    for folder in ('.local/share/Steam', '.steam/steam', '.steam/root'):
        path = P.home() / folder / 'logs/systemmanager.txt'
        try:
            with path.open('rb') as fp:
                fp.seek(max(0, fp.seek(0, 2) - 128000))
                text = fp.read().decode(errors='replace')
        except FileNotFoundError:
            continue
        except OSError as exc:
            return '', f'无法读取 Steam 日志：{exc}'
        text = text.rsplit('Client version:', 1)[-1]
        text = re.split(r'(?:PeriodicUpdateCheck: starting periodic update check|CSystemManagerCheckForUpdateJob: starting)', text)[-1]
        return text, ''
    return '', '未找到当前用户的 Steam 日志'


def steam_report(text, error=''):
    fields = {'检测时间': '无记录', '客户端更新': '未记录', '系统更新返回值': '未记录',
              '系统更新结果': '未记录', 'BIOS 更新': '未记录', '可用更新数量': '未记录', '待重启数量': '未记录'}
    status = error or '本次会话尚无检测结果'
    for line in text.splitlines():
        m = re.match(r'^\[([^]]+)\]\s+(YieldingCheckForUpdateSteamClient|YieldingCheckForUpdateOS|YieldingCheckForUpdateBIOS|CSystemManagerCheckForUpdateJob): (.*)$', line)
        if not m:
            continue
        stamp, tag, msg = m.groups()
        fields['检测时间'] = stamp
        status = '检测中或记录不完整'
        if tag == 'YieldingCheckForUpdateSteamClient':
            value = re.search(r'available:\s*([01])\b', msg)
            if value:
                fields['客户端更新'] = '有可用更新' if value[1]=='1' else '无可用更新'
        elif tag == 'YieldingCheckForUpdateOS':
            value = re.search(r'returned:\s*(-?\d+)', msg)
            if value:
                fields['系统更新返回值'] = value[1]
                fields['系统更新结果'] = {'0':'报告有可用更新', '7':'接口报告无可用更新（不代表已联网）'}.get(value[1], '检测异常，请查看更新日志')
            elif 'update available to version' in msg:
                version = msg.split('update available to version',1)[1].strip()
                fields['系统更新结果'] = '有更新，但未解析出版本号' if version=='parse error' else '有可用更新：'+version
            elif 'up to date' in msg and fields['系统更新返回值']=='未记录':
                fields['系统更新结果'] = 'Steam 显示已是最新'
        elif tag == 'YieldingCheckForUpdateBIOS':
            if 'up to date' in msg:
                fields['BIOS 更新'] = '无可用更新'
            elif 'update available' in msg:
                fields['BIOS 更新'] = '有可用更新'
        else:
            counts = re.search(r'nAvailable=(\d+)\s+nRestartPendingCount=(\d+)', msg)
            if counts:
                fields['可用更新数量'], fields['待重启数量'] = counts.groups()
                status = '已完成'
                break
    if status != '已完成' and fields['检测时间'] != '无记录':
        fields['检测时间'] += '（最后一条记录）'
    return '\n'.join(['检测状态：'+status] + [f'{k}：{v}' for k,v in fields.items()])


def steam_log():
    text, error = steam_session()
    lines = [line for line in text.splitlines() if 'YieldingCheckForUpdate' in line or 'CSystemManagerCheckForUpdateJob:' in line]
    return '\n'.join(lines[-20:]) or error or '本次会话尚无检测记录。'


def image_info(boot):
    image = boot.get('container-image-reference') or boot.get('origin') or ''
    leaf = image.split('@', 1)[0].rsplit('/', 1)[-1]
    variant, _, tag = leaf.partition(':')
    name = {'bazzite-deck-gnome':'Bazzite Deck GNOME', 'bazzite-deck':'Bazzite Deck',
            'bazzite-gnome':'Bazzite GNOME', 'bazzite':'Bazzite'}.get(variant, variant if variant.startswith('bazzite-') else 'Bazzite')
    channel = {'stable':'Stable（稳定）','testing':'Testing（测试）','unstable':'Unstable（不稳定）'}.get(tag, tag or '未提供镜像标签')
    return name, channel, image or '未记录'


def short_id(d):
    checksum = d.get('checksum') or d['id'].rsplit('-',1)[-1].split('.')[0]
    serial = d['id'].rsplit('.',1)[-1] if '.' in d['id'] else ''
    return checksum[:12] + ('.'+serial if serial else '')


def pin_text(d):
    return {True:'是', False:'否'}.get(d.get('pinned'), '未知')


def label(d):
    # Also used in the Pin and recovery confirmation dialogs.
    role = '当前运行' if d.get('booted') else ('等待启动' if d.get('staged') else '未运行')
    return (f"部署版本：{d.get('version') or '未知'}　部署 ID：{short_id(d)}\n"
            f"运行状态：{role}　是否固定：{pin_text(d)}\n"
            f"分层软件包：{', '.join(d.get('requested-packages') or []) or '无'}")


def describe_deployments(ds, boot):
    # OSTree's default is first. A non-booted entry is not necessarily a rollback.
    def ref(d):
        return f"{d.get('version') or '未知版本'}（部署 ID：{short_id(d)}）"
    default = ds[0]
    staged = [d for d in ds if d.get('staged') and not d.get('booted')]
    if not default.get('booted') and default not in staged:
        staged.insert(0, default)
    rollback = None
    if len(ds)>1:
        try:
            raw = out('/usr/bin/ostree', 'admin', 'status', timeout=5)
            for d in ds:
                if d.get('booted') or d in staged or d.get('osname') != boot.get('osname'):
                    continue
                key = d['id'].removeprefix((d.get('osname') or '') + '-')
                if any(key in line.split() and '(rollback)' in line for line in raw.splitlines()):
                    rollback = d
                    break
        except (OSError, RuntimeError, sp.TimeoutExpired):
            pass
    candidates = [d for d in ds if not d.get('booted') and d not in staged and d.get('osname')==boot.get('osname')]
    fallback = '未确认（见下方部署明细）' if candidates else '无'
    nxt = '仍为当前部署' if default.get('booted') else ref(default)
    lines = ['当前部署：'+ref(boot), '默认启动项：'+nxt,
             '回退部署：'+(ref(rollback) if rollback else fallback),
             '当前部署固定（Pin）：'+pin_text(boot),
             '待启动部署：'+('；'.join(map(ref, staged)) if staged else '无')]
    if staged:
        lines.append('重启提示：请先核对默认启动项。待启动部署不一定是新版系统。')
    more = []
    for index, d in enumerate(ds):
        role = '当前运行' if d.get('booted') else ('待启动' if d in staged else ('回退' if d==rollback else '其他保留部署'))
        more.extend([f"部署 {index}（{role}）　版本：{d.get('version') or '未知'}　固定：{pin_text(d)}",
                     '分层软件包：'+(', '.join(d.get('requested-packages') or []) or '无'), '完整部署 ID：'+d['id'], ''])
    return lines, more


UNIT_NAMES = {'uupd.timer':'Bazzite 自动更新计时器', 'uupd.service':'Bazzite 后台更新任务',
              MANUAL:'更新 App 手动任务', 'rpm-ostreed-automatic.timer':'rpm-ostree 自动更新计时器',
              'bootc-fetch-apply-updates.timer':'bootc 自动更新计时器', SERVICE:'本工具的开机保护服务'}
UNIT_CONFIG = {'enabled':'开机启用', 'disabled':'开机未启用', 'enabled-runtime':'本次开机启用',
               'static':'按需启动', 'masked':'持续屏蔽', 'masked-runtime':'仅本次开机屏蔽',
               'not-found':'未安装', 'loaded':'已加载'}
UNIT_RUNTIME = {'inactive':'未运行', 'active':'运行中', 'failed':'上次运行失败',
                'activating':'正在启动或执行', 'deactivating':'正在停止', 'reloading':'重新加载中'}


def unit_description(name, unit):
    config = unit.get('UnitFileState') or unit['LoadState']
    active = unit['ActiveState']
    run = UNIT_RUNTIME.get(active,'状态未识别')
    if active=='active' and name.endswith('.timer'):
        run = '已启动，等待触发' if unit.get('SubState')=='waiting' else '计时器已启动'
    elif active=='active' and unit.get('SubState')=='exited':
        run = '已执行完毕'
    elif active=='inactive' and name == SERVICE:
        run = '当前未运行'
    if unit.get('Job'):
        run += '，有排队任务'
    return (f'{UNIT_NAMES[name]}（{name}）\n'
            f'  启动设置：{UNIT_CONFIG.get(config,"未识别")}（{config}）　运行状态：{run}（{active}）')


def app_protection(manual):
    setting = manual.get('UnitFileState')
    if manual['LoadState']=='masked' or setting in ('masked','masked-runtime'):
        result = {'masked':'已开启（跨重启）','masked-runtime':'已开启（仅本次开机）'}.get(setting,'服务已屏蔽')
        rec = mask_info()
        path = (P('/run/systemd/system') if rec.get('temporary') else SYSTEM) / MANUAL
        if not same_mask(path,rec):
            result += '，非本工具设置或已被改动'
        return result
    if manual['LoadState']=='not-found':
        return '未找到手动更新服务，无法验证'
    return '未开启（允许启动更新）' if manual['LoadState']=='loaded' else '服务状态异常，无法验证'


def game_protection(service):
    mode = load(MODE).get('mode')
    present = exists(MARK)
    regular = present and stat.S_ISREG(MARK.lstat().st_mode)
    owned = regular and owned_marker()
    marker = '不存在'
    notes = []
    if regular:
        marker = '存在（本工具创建）' if owned else '存在（来源未确认，解除保护时不会删除）'
    elif present:
        marker = '路径异常，无法验证'
    detection = '未屏蔽（允许检查）'
    install, explanation = '未拦截', '已有的「应用」按钮仍可能启动更新'
    if strict_active():
        detection = '已屏蔽（严格模式）'
        install, explanation = '已拦截', '仅限游戏模式的系统更新入口'
    elif mount_ids() or not compatible() or (present and not regular):
        detection = '无法确认（更新接口或标记异常）'
        install, explanation = '无法确认', '请勿点击「应用」测试'
    elif regular:
        detection = '已屏蔽（临时标记生效）'
        if not owned:
            notes.append('标记说明：即使关闭开机保护，本次开机仍可能跳过检查。')
    enabled = service.get('UnitFileState')=='enabled'
    startup = '已启用' if enabled and mode in ('compat','strict') else '未启用'
    if service['ActiveState']=='failed':
        startup += '，上次开机执行失败'
    elif enabled and not mode:
        startup = '服务已启用，但未配置保护模式'
    config = {'strict':'严格模式（实验）', 'compat':'兼容模式', None:'未配置'}.get(mode,'未知')
    return detection, install, config, startup, marker, explanation, notes


def snapshot():
    known_os()
    data, ds, boot = deployment()
    services = units(*UNIT_NAMES)
    name, channel, image = image_info(boot)
    version = boot.get('version') or '未知'
    transaction = data['transaction']
    txn = '空闲（rpm-ostree 当前没有执行升级或部署操作）'
    if transaction:
        action = transaction[0] if isinstance(transaction,list) else str(transaction)
        txn = '进行中（'+str(action)+'）'
    running = [UNIT_NAMES[n] for n in (MANUAL, 'uupd.service') if not quiet(services[n])]
    jobs = '、'.join(running)+'正在运行或排队' if running else '没有正在运行或排队的任务'
    timers = [services[n] for n in TIMERS]
    if any(t.get('UnitFileState','').startswith('enabled') or not quiet(t) for t in timers):
        timers_text = '有已启用、运行或排队的计时器'
    elif any(t['ActiveState']=='failed' or t['LoadState'] not in ('loaded','masked','not-found') for t in timers):
        timers_text = '存在异常，请查看更新服务'
    elif all(t['LoadState']=='not-found' for t in timers):
        timers_text = '未找到已知计时器'
    else:
        timers_text = '未启用（不含 Steam 主动检测）'
    app = app_protection(services[MANUAL])
    detection, install, config, startup, marker, explanation, marker_notes = game_protection(services[SERVICE])
    deployments, identities = describe_deployments(ds,boot)
    headline = '\n'.join([
        f'系统版本：{version}　当前部署固定：{pin_text(boot)}',
        '系统更新事务：'+('进行中' if transaction else '空闲')+'　待启动部署：'+('有，请核对' if pending(ds) else '无'),
        '游戏模式更新检测：'+detection,
        '游戏模式开机保护：'+startup+'　安装拦截：'+install,
        '更新 App 防误触：'+app,
        '后台更新计时器：'+timers_text])
    if running:
        headline += '\n更新任务：'+jobs
    service_note = '开机保护服务只在启动时执行一次，无需常驻。实际效果请看「游戏模式更新检测」。'
    details = [
        '【系统信息】', '系统名称：'+name, '系统版本：'+version, '系统分支：'+channel, '当前内核：'+platform.release(),
        '', '【系统部署】', *deployments, '系统更新事务：'+txn, 'Bazzite 更新任务：'+jobs,
        '固定说明：Pin 只保留部署供回退，不会阻止系统更新。',
        '', '【更新保护】', '游戏模式更新检测：'+detection, '已配置的屏蔽方式：'+config,
        '游戏模式开机保护：'+startup, '检测标记（/tmp/upgrade-installed）：'+marker,
        *marker_notes, f'游戏模式安装拦截：{install}（{explanation}）', '更新 App 防误触：'+app, '后台更新计时器：'+timers_text,
        '', '【Steam 最近一次检测】', steam_report(*steam_session()),
        '统计范围：Steam 报告的全部更新；待重启数量不是系统待启动部署数。',
        '如需确认仓库是否有新版本，请用「联网检查系统更新（不安装）」。',
        '', '【更新服务】', service_note, *(unit_description(n, d) for n,d in services.items()),
        '', '【部署明细】', '系统镜像：'+image, *identities]
    return headline, '\n'.join(details).rstrip(), ds, boot, services


def manual_check():
    return '【联网检查系统更新】\n查询命令：uupd update-check\n检测结果：'+query_image()


def query_image():
    known_os()
    p=execute('/usr/bin/uupd','update-check',timeout=100,check=False)
    raw=p.stdout.strip(); err=p.stderr.strip()
    if re.search(r'\b(error|fatal|failed|timeout|unreachable)\b',err+'\n'+raw,re.I):
        return '检测出错，不能判断是否有更新。\n错误信息：'+(err or raw)[-520:]
    if p.returncode==77 and raw.lower() in ('','false') and not err:
        return '查询完成：uupd 报告当前系统镜像无可用更新。'
    if p.returncode==0 and raw.lower()=='true':
        return '检测到系统镜像更新。此接口未提供目标版本。\n未解除保护，也未执行安装。'
    return f'无法确认结果（退出码 {p.returncode}）。没有执行安装。\n命令输出：'+((err or raw)[-520:] or '无')


def logs():
    res=execute('/usr/bin/journalctl','--no-pager','-b','-n','35','-u',MANUAL,'-u','rpm-ostreed.service','-u',SERVICE,'-o','short-iso',check=False)
    journal = '\n'.join(line[:340] for line in (res.stdout or res.stderr).splitlines())
    return ('【Steam 最近一次检测】\n'+steam_report(*steam_session())+
            '\n\n【Steam 原始日志】\n来源：Steam/logs/systemmanager.txt（最近一次检测）\n'+steam_log()+
            '\n\n【本次开机的更新服务日志】\n范围：更新 App、系统部署和开机保护服务，最多 35 条。\n'+
            (journal or '当前用户没有可读记录。'))


def dialog(*args,text=None):
    cmd=[ZEN,'--title='+TITLE,'--width=620',*args]
    p=sp.run(cmd,text=True,input=text,capture_output=True)
    if p.returncode not in (0,1,5):
        raise RuntimeError(p.stderr.strip() or 'Zenity 无法显示窗口。')
    return p.stdout.strip() if p.returncode==0 else None


def checking():
    # Keep a visible window during the only network request. No apply action.
    progress=sp.Popen([ZEN,'--progress','--pulsate','--no-cancel','--auto-close',
                       '--width=460','--title='+TITLE,'--text=正在查询系统镜像，不会安装更新…'],
                      stdin=sp.PIPE,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    try:
        try:
            return manual_check()
        except sp.TimeoutExpired:
            return '【联网检查系统更新】\n检测结果：查询超时，无法判断更新状态。保护设置未变化。'
    finally:
        try:
            progress.communicate(b'100\n',timeout=2)
        except sp.TimeoutExpired:
            progress.terminate(); progress.wait()


def notice(msg,err=False):
    dialog('--error' if err else '--info','--no-markup','--text='+msg)


def viewer(title,msg):
    dialog('--text-info','--height=540','--font=Monospace 11','--ok-label=关闭',text=title+'\n\n'+msg)


def choose(header,entries, *, home=False):
    args=['--list','--height=520','--text='+html.escape(header),'--column=ID','--column=操作','--hide-column=1','--print-column=1','--ok-label=选择','--cancel-label='+('退出' if home else '返回')]
    for key,val in entries:
        args.extend([key,val])
    return dialog(*args)


def confirm(title,msg):
    return dialog('--question','--default-cancel','--no-markup','--text='+title+'\n\n'+msg,'--ok-label=确认','--cancel-label=取消') is not None


def elevate(op,token):
    need(op in PROMPTS,'非法操作。')
    p=sp.run(['/usr/bin/pkexec','/usr/bin/python3','-I','-B','-c',ADMIN_CMD,op,token],text=True,capture_output=True)
    if p.returncode in (126,127):
        return '未取得授权。请查看状态。'
    need(p.returncode==0,(p.stderr or p.stdout or '操作未完成，请核对实际状态。')[-1000:])
    return p.stdout.strip()


def act(op,ds,boot,services):
    title,msg=PROMPTS[op]; token=''
    if op=='unpin':
        entries=[(d['id'],label(d)) for d in ds if d.get('pinned')]
        need(entries,'没有已固定的部署。')
        token=choose('选择解除固定的部署',entries)
        if not token:
            return
        msg+='\n'+dict(entries)[token]
    elif op=='pin':
        token=boot['id']; msg+='\n'+label(boot)
    elif op=='discard':
        need(ds[0].get('staged') and not ds[0].get('pinned'),'没有符合移除条件的部署。只有已暂存（staged）且未固定的待启动部署才能移除。')
        token=ds[0]['id']; msg+='\n'+label(ds[0])
    elif op=='cancel':
        d=services[MANUAL]; token=d.get('InvocationID','')
        need(token and d['ActiveState'] in ('active','activating'),'未发现运行中的手动更新服务。')
    if not confirm(title,msg):
        return
    if op in ('discard','strict','cancel','unpin'):
        word={'discard':'REMOVE','strict':'STRICT','cancel':'STOP','unpin':'UNPIN'}[op]
        if dialog('--entry','--text='+title+'：请输入 '+word+' 继续。')!=word:
            return
    notice('【'+title+'】\n操作结果：'+elevate(op,token))


MENUS={
'game':('游戏模式更新控制',['verify','compat','strict','game-off']),
'app':('更新应用防误触',['verify','app-trial','app-on','app-off']),
'auto':('后台自动更新管理',['verify','pause','resume']),
'pins':('系统部署固定（Pin）',['verify','pin','unpin']),
'recovery':('更新事务与恢复',['verify','logs','cancel','discard','rollback'])}
OPTIONS={'verify':'查看详细状态 / 验证保护','logs':'查看更新日志','rollback':'已重启后的恢复说明','check':'联网检查系统更新（不安装）',
         **{k:v[0] for k,v in MENUS.items()},**{k:v[0] for k,v in PROMPTS.items()}}


def gui():
    need(os.geteuid()!=0,'请以普通桌面用户启动，不要使用 sudo。')
    while True:
        header,info,ds,boot,services=snapshot()
        op=None
        try:
            op=choose(header,[(k,OPTIONS[k]) for k in ('verify','game','app','auto','check','pins','recovery','restore')],home=True)
            if not op:
                return
            if op in MENUS:
                title,keys=MENUS[op]
                op=choose(title+'\n\n'+header,[(k,OPTIONS[k]) for k in keys])
                if not op:
                    continue
            if op=='verify':
                viewer('本地状态 · 不联网',info)
            elif op=='logs':
                viewer('更新日志',logs())
            elif op=='rollback':
                viewer('已重启后的恢复', '先保存工作并备份个人文件。核对部署列表、版本号、分层包及部署 ID。\n开机时在 GRUB 选择已经验证过的旧部署。\n无法确认旧部署时请勿删除任何部署。Pin 不会保留个人文件或回滚 Steam 客户端。\n\n'+info)
            elif op=='check':
                if confirm(OPTIONS[op],'仅查询系统镜像，保护保持不变。网络超时上限为 100 秒。'):
                    notice(checking())
            else:
                act(op,ds,boot,services)
        except Exception as exc:
            notice('【'+OPTIONS.get(op,'操作')+'】\n未完成：'+str(exc),True)


def main():
    arg=sys.argv[1:] or ['status']
    try:
        if arg==['--gui']:
            gui()
        elif arg==['status']:
            print(snapshot()[1])
        elif arg==['logs']:
            print(logs())
        elif arg==['check']:
            print(manual_check())
        elif arg==['--help']:
            print('【Bazzite 系统更新控制】\nstatus：本地系统与保护状态（默认）\nlogs：查看更新日志\ncheck：联网查询系统镜像，不安装\n--gui：打开图形界面')
        else:
            raise RuntimeError('使用 status、logs、check 或 --gui。')
    except Exception as exc:
        action = {'--gui':'打开更新控制工具','status':'读取本机状态','logs':'读取更新日志','check':'联网检查系统更新'}.get(arg[0],TITLE)
        error = '【'+action+'】\n未完成：'+str(exc)
        if arg==['--gui'] and os.path.exists(ZEN):
            notice(error,True)
        else:
            print(error,file=sys.stderr)
        return 1
    return 0
