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
'strict':('启用严格模式（实验）','会用只读系统程序之外的替身挂载覆盖 Steam 更新入口，阻止该入口查询和安装。未实机验证，可能导致 Steam 报错。不影响独立更新 App。'),
'game-off':('恢复游戏模式检测','移除本工具的开机服务和能确认归属的标记或挂载。Steam 下次检测可能恢复「应用」。'),
'app-trial':('仅本次开机防误触','临时屏蔽 uupd-manual.service，重启失效。可能连带阻止该 App 的 Flatpak 等更新，App 可能报错或误报成功。'),
'app-on':('持续开启 App 防误触','屏蔽 uupd-manual.service，跨重启保留。建议先试用，若已试用请先解除。也会影响通过此服务更新的其他模块。'),
'app-off':('解除 App 防误触','仅移除本工具建立的服务屏蔽。之后点击更新 App 可能直接开始更新。'),
'pause':('暂停后台计时器','只处理列出的三个系统计时器，记录其原有状态。不阻止手动更新。'),
'resume':('恢复后台计时器','只恢复本工具暂停的项目。原来运行的计时器可能立即触发更新。'),
'pin':('固定当前部署','保留当前系统作为回退选项。会占用磁盘空间，不会锁住更新或备份个人文件。'),
'unpin':('解除所选部署的固定','后续更新可以清理此部署。请核对版本和部署编号。'),
'cancel':('尝试取消本次系统升级','仅支持明确识别的更新 App 系统升级。停止手动更新服务，再取消同一事务。不会撤销其他模块已完成的更改。'),
'discard':('移除待启动部署','将删除所选待启动部署，包括其中的分层或配置变更。此操作不可撤销，不是普通的清缓存。'),
'restore':('恢复本工具的保护设置','移除工具的游戏模式保护、服务屏蔽和计时器修改。原先运行的计时器可能立即触发更新。保留 Pin、所有部署及外部标记。')}


def steam_log():
    for folder in ('.local/share/Steam','.steam/steam','.steam/root'):
        f=P.home()/folder/'logs/systemmanager.txt'
        if not f.is_file():
            continue
        with f.open('rb') as fp:
            fp.seek(max(0,fp.seek(0,2)-128000))
            text=fp.read().decode(errors='replace')
        chunk=text.rsplit('Client version:',1)[-1]
        chunk=chunk.rsplit('CSystemManagerCheckForUpdateJob: starting',1)[-1]
        lines=[]
        for line in chunk.splitlines():
            m=re.search(r'^\[(.*?)\].*?([a-zA-Z]+): .*?(returned: \d+|available:\d+|nAvailable=\d+ nRestartPendingCount=\d+|up to date|update available to version parse error)$',line)
            if m and m[2] in ('YieldingCheckForUpdateSteamClient','YieldingCheckForUpdateOS','YieldingCheckForUpdateBIOS','CSystemManagerCheckForUpdateJob'):
                tag={'YieldingCheckForUpdateSteamClient':'客户端','YieldingCheckForUpdateOS':'OS','YieldingCheckForUpdateBIOS':'BIOS','CSystemManagerCheckForUpdateJob':'合计'}[m[2]]
                lines.append(f'{m[1]}  {tag}  {m[3]}')
        return '\n'.join(lines[-7:]) or '本次 Steam 会话还没有完整的检测结果。'
    return '本用户没有 Steam 检测记录。'


def label(d):
    return '{} · {} · {}{}{}'.format(d.get('version','未知版本'),d['id'].split('-')[-1][:12],
        '当前' if d.get('booted') else ('待启动' if d.get('staged') else '其他部署'),
        ' · 已固定' if d.get('pinned') else '', ' · '+','.join(d.get('requested-packages') or []) if d.get('requested-packages') else '')


def snapshot():
    known_os(); data,ds,boot=deployment()
    services=units(MANUAL,'uupd.service',SERVICE,*TIMERS)
    mode=load(MODE).get('mode')
    on=services[SERVICE].get('UnitFileState')=='enabled'
    checked=compatible()
    if strict_active():
        actual='严格挂载生效（实验）'
    elif mount_ids():
        actual='其他挂载，待核对'
    elif not checked:
        actual='接口变化，保护未验证'
    elif owned_marker():
        actual='兼容标记生效'
    elif exists(MARK):
        actual='外部标记（不接管）' if stat.S_ISREG(MARK.lstat().st_mode) else '标记异常'
    else:
        actual='正常检测'
    auto={'strict':'严格','compat':'兼容'}.get(mode,'未配置')
    auto+=' · 开机'+('已启用' if on else '未启用')
    manual=services[MANUAL]
    app={'masked':'持续屏蔽','masked-runtime':'本次屏蔽','static':'未屏蔽'}.get(manual.get('UnitFileState'),manual['LoadState'])
    if manual['LoadState']=='masked':
        rec=mask_info()
        path=(P('/run/systemd/system') if rec.get('temporary') else SYSTEM)/MANUAL
        if not same_mask(path,rec):
            app+='（外部或已变化）'
    activity='事务进行中' if data['transaction'] else ('更新服务运行中' if not all(quiet(services[n]) for n in (MANUAL,'uupd.service')) else '空闲')
    timers='有启用或运行的项目' if any(services[n].get('UnitFileState','').startswith('enabled') or not quiet(services[n]) for n in TIMERS) else '未见启用项'
    headline=(f"{boot.get('version','未知')}  ·  {activity}  ·  "+('有待启动部署' if pending(ds) else '无待启动部署')+
              ('  ·  已固定' if boot.get('pinned') else '  ·  未固定')+
              f'\n游戏模式：{actual}   /   {auto}\n更新 App：{app}   /   计时器：{timers}')
    details=[headline,'','系统镜像：'+boot.get('container-image-reference','未知'),'内核：'+platform.release(),
             '事务：'+str(data['transaction'] or '无'),'','部署（按 OSTree 顺序）']
    for i,d in enumerate(ds):
        details.extend([str(i)+' · '+label(d),'    '+d['id']])
    details+=['','服务（启用状态 / 运行状态）']
    for name,d in services.items():
        details.append(name+'   '+(d.get('UnitFileState') or d['LoadState'])+' / '+d['ActiveState'])
    details+=['','Steam 本次会话的最近检测',steam_log(),'','“最新”可能是保护返回的结果，不代表仓库无更新。',
              '兼容模式仅影响检测；App 防误触不拦截其他更新入口。']
    return headline,'\n'.join(details),ds,boot,services


def manual_check():
    known_os()
    p=execute('/usr/bin/uupd','update-check',timeout=100,check=False)
    raw=p.stdout.strip(); err=p.stderr.strip()
    if re.search(r'\b(error|fatal|failed|timeout|unreachable)\b',err+'\n'+raw,re.I):
        return '检测出错，不能判断是否有更新。\n'+(err or raw)[-520:]
    if p.returncode==77 and raw.lower() in ('','false') and not err:
        return '查询完成：uupd 报告当前系统镜像无可用更新。'
    if p.returncode==0 and raw.lower()=='true':
        return '检测到系统镜像更新。此接口未提供目标版本。\n未解除保护，也未执行安装。'
    return f'无法确认结果（退出码 {p.returncode}）。没有执行安装。\n'+(err or raw)[-520:]


def logs():
    res=execute('/usr/bin/journalctl','--no-pager','-b','-n','35','-u',MANUAL,'-u','rpm-ostreed.service','-u',SERVICE,'-o','short-iso',check=False)
    return 'Steam\n'+steam_log()+'\n\n本次开机的更新服务日志（当前用户可读部分）\n'+'\n'.join(s[:340] for s in (res.stdout or res.stderr).splitlines())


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
            return '查询超时，无法判断更新状态。保护设置未变化。'
    finally:
        try:
            progress.communicate(b'100\n',timeout=2)
        except sp.TimeoutExpired:
            progress.terminate(); progress.wait()


def notice(msg,err=False):
    dialog('--error' if err else '--info','--no-markup','--text='+msg)


def viewer(title,msg):
    dialog('--text-info','--height=510','--font=Monospace 11','--ok-label=关闭',text=title+'\n\n'+msg)


def choose(header,entries, *, home=False):
    args=['--list','--height=490','--text='+html.escape(header),'--column=ID','--column=操作','--hide-column=1','--print-column=1','--ok-label=选择','--cancel-label='+('退出' if home else '返回')]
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
        need(ds[0].get('staged') and not ds[0].get('pinned'),'没有可移除的未固定 staged 部署。')
        token=ds[0]['id']; msg+='\n'+label(ds[0])
    elif op=='cancel':
        d=services[MANUAL]; token=d.get('InvocationID','')
        need(token and d['ActiveState'] in ('active','activating'),'未发现运行中的手动更新服务。')
    if not confirm(title,msg):
        return
    if op in ('discard','strict','cancel','unpin'):
        word={'discard':'REMOVE','strict':'STRICT','cancel':'STOP','unpin':'UNPIN'}[op]
        if dialog('--entry','--text=再次确认：请输入 '+word+' 继续。')!=word:
            return
    notice(elevate(op,token))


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
            notice(str(exc),True)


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
            print('status | logs | check (network, query only) | --gui')
        else:
            raise RuntimeError('使用 status、logs、check 或 --gui。')
    except Exception as exc:
        if arg==['--gui'] and os.path.exists(ZEN):
            notice(str(exc),True)
        else:
            print(str(exc),file=sys.stderr)
        return 1
    return 0
