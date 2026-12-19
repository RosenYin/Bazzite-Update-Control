# Bundled with guard.py by build-desktop.sh. No user-supplied file names or commands.
STATE=BASE/'state.json'
MODE=BASE/'mode.json'
UNIT=SYSTEM/SERVICE
BOOTPY=BASE/'boot.py'


def managed_files():
    return [(BOOTPY,BOOT_SOURCE,0o644),(WRAPPER,STRICT,0o755),(UNIT,UNIT_SOURCE,0o644)]


def assert_owned(p,text):
    if exists(p):
        s=p.lstat()
        need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode & 0o022
             and p.read_text()==text,'文件不属于此版本或已被改动，拒绝覆盖：'+str(p))


def game_on(mode):
    directory(BASE); secure(SYSTEM)
    need(not exists(SYSTEM/(SERVICE+'.d')) and not exists(P('/run/systemd/system')/(SERVICE+'.d')), '同名服务存在额外配置，未修改。')
    for p,text,_ in managed_files():
        assert_owned(p,text)
    old=load(MODE).get('mode')
    need(not old or old==mode,'请先恢复游戏模式检测，再切换模式。')
    if mode=='strict':
        need(not exists(MARK),'存在外部标记，请先确认来源或完整重启。')
    need(compatible() or (mode=='strict' and strict_active()),'接口版本未知或存在其他挂载，未启用。')
    enabled=units(SERVICE)[SERVICE]
    need(enabled['LoadState'] in ('loaded','not-found'),'检测到其他服务设置。')
    if not exists(UNIT):
        need(enabled['LoadState']=='not-found','存在同名服务，未修改。')
    try:
        for p,text,perm in managed_files():
            if not exists(p):
                create(p,text,perm)
        ctl('daemon-reload'); ctl('enable',SERVICE)
        need(units(SERVICE)[SERVICE].get('UnitFileState')=='enabled','开机服务启用失败。')
        # Apply immediately; boot will use the same code and checks. No service restart needed.
        msg=activate(mode)
        save(MODE,{'mode':mode})
        return msg+'\n已开启开机保护。不会清除 Steam 已缓存的「应用」。'
    except Exception:
        if not old:
            game_off()
        raise


def game_off():
    for p,text,_ in managed_files():
        assert_owned(p,text)
    if exists(UNIT):
        ctl('disable','--now',SERVICE)
    remove_guard()
    MODE.unlink(missing_ok=True)
    for p,_,_ in managed_files():
        p.unlink(missing_ok=True)
    ctl('daemon-reload')
    return ('已移除本工具的游戏模式保护。'+('外部或已变化的标记未删除，可能仍影响本次开机。' if exists(MARK) else '等待 Steam 下次检测刷新。'))


def mask_path(temporary):
    return (P('/run/systemd/system') if temporary else SYSTEM)/MANUAL


def mask_app(temporary):
    d=units(MANUAL)[MANUAL]
    need(d['LoadState']=='loaded' and d.get('UnitFileState')=='static','服务不存在、已被屏蔽或配置有变化。未接管。')
    need(not mask_info() and not any(exists(mask_path(t)) for t in (True,False)),'已有自定义设置，请先核对。')
    p=mask_path(temporary); secure(p.parent)
    args=['--runtime'] if temporary else []
    ctl('mask',*args,MANUAL)
    need(p.is_symlink() and os.readlink(p)=='/dev/null','未能核对服务屏蔽。')
    rec={'temporary':temporary,'stamp':fingerprint(p),'boot':BOOT.read_text().strip()}
    try:
        save(RUN/'trial.json' if temporary else BASE/'mask.json',rec)
    except Exception:
        if same_mask(p,rec):
            p.unlink(); ctl('daemon-reload')
        raise
    need(units(MANUAL)[MANUAL]['LoadState']=='masked','尚未生效；请检查服务状态并恢复。')
    return ('本次开机' if temporary else '持续')+'阻止了更新 App 启动手动服务。不能阻止其他入口。'


def unmask_app():
    rec=mask_info()
    if not rec:
        return '没有本工具创建的 App 保护。'
    p=mask_path(rec['temporary'])
    if exists(p):
        need(same_mask(p,rec),
             '服务屏蔽已被外部更改，拒绝删除。')
        # Only unlink the exact owned symlink, not a separate runtime or vendor mask.
        p.unlink(); ctl('daemon-reload')
    (RUN/'trial.json' if rec['temporary'] else BASE/'mask.json').unlink()
    d=units(MANUAL)[MANUAL]
    return '已解除本工具的 App 保护。当前服务：'+d['LoadState']+'。'


def pause_timers(state):
    before=units(*TIMERS)
    for name,d in before.items():
        if d['LoadState'] in ('masked','not-found'):
            continue
        need(d['LoadState']=='loaded' and d.get('UnitFileState') in ('enabled','disabled')
             and d['ActiveState'] in ('active','inactive') and not d.get('Job'), '计时器状态特殊，不自动改动：'+name)
    for name,d in before.items():
        if d['LoadState']!='loaded':
            continue
        enabled=d['UnitFileState']=='enabled'; active=d['ActiveState']=='active'
        if enabled or active:
            state.setdefault('timers',{}).setdefault(name,[enabled,active]); save(STATE,state)
            if enabled:
                ctl('disable',name)
            if active:
                ctl('stop',name)
            after=units(name)[name]
            need(quiet(after) and after['UnitFileState']=='disabled','暂停失败，保留恢复记录：'+name)
    return '三个已知计时器中，已暂停原先启用或运行的项目。未改动原本关闭的项目。'


def resume_timers(state):
    records=state.get('timers',{})
    for name in list(records):
        need(name in TIMERS,'未知计时器。')
        d=units(name)[name]
        need(d['LoadState']=='loaded' and d['UnitFileState'] in ('enabled','disabled'),'计时器已被外部修改：'+name)
        enabled,active=records[name]
        if enabled and d['UnitFileState']!='enabled':
            ctl('enable',name)
        if active and d['ActiveState']!='active':
            ctl('start',name)
        after=units(name)[name]
        need((not enabled or after['UnitFileState']=='enabled') and (not active or after['ActiveState']=='active'),'恢复未完成：'+name)
        del records[name]; save(STATE,state)
    return '已恢复本工具记录的计时器。'


def pin_action(op,token,ds,boot):
    matches=[(i,d) for i,d in enumerate(ds) if d['id']==token]
    need(len(matches)==1,'部署列表已变化，请重新选择。')
    i,d=matches[0]
    if op=='pin':
        need(d==boot and d.get('pinned') is False,'当前部署已变化或已固定。')
        out('/usr/bin/ostree','admin','pin','booted')
    else:
        need(d.get('pinned') is True,'所选部署未固定。')
        out('/usr/bin/ostree','admin','pin','--unpin',str(i))
    after=deployment()[1]
    need(any(x['id']==token and x.get('pinned')==(op=='pin') for x in after),'未确认结果，请刷新部署列表。')
    return '部署固定状态已核验。不会阻止升级，也不备份用户数据。'


def stop_upgrade(token):
    d=units(MANUAL)[MANUAL]
    need(token and token==d.get('InvocationID') and d['ActiveState'] in ('active','activating'),'手动更新任务已变化。')
    # Confirm the exact command, membership and rpm-ostree transaction before touching it.
    matches=[]
    for f in P('/proc').glob('[0-9]*/cmdline'):
        try:
            if f.read_bytes().split(b'\0')[:3] in ([b'/usr/bin/rpm-ostree',b'upgrade',b''],[b'rpm-ostree',b'upgrade',b'']) and ('/'+MANUAL+'\n') in (f.parent/'cgroup').read_text():
                matches.append(f)
        except (OSError,UnicodeError):
            continue
    txn=deployment()[0]['transaction']
    need(len(matches)==1 and isinstance(txn,list) and txn and txn[0]=='Upgrade' and units(MANUAL)[MANUAL].get('InvocationID')==token,
         '无法唯一确认手动 App 的 rpm-ostree 升级，未中止。')
    ctl('stop',MANUAL,timeout=110)
    current=deployment()[0]['transaction']
    if current:
        need(current==txn,'事务已变化，不对新事务执行取消。')
        out('/usr/bin/rpm-ostree','cancel',timeout=90)
    for _ in range(10):
        data,ds,_=deployment()
        if not data['transaction'] and quiet(units(MANUAL)[MANUAL]):
            return '事务已停止。'+('仍有待启动部署，请勿急于重启。' if pending(ds) else '没有待启动部署。')
        time.sleep(1)
    raise RuntimeError('未确认停止，请查看详细状态，勿强制关机。')


def admin(op,token=''):
    need(os.geteuid()==0,'需要管理员授权。'); known_os()
    with locked():
        if op=='cancel':
            return stop_upgrade(token)
        ds,boot=idle(op in ('pin','unpin','discard'))
        if op in ('pin','unpin'):
            return pin_action(op,token,ds,boot)
        if op=='discard':
            need(len(ds)>1 and ds[1]['booted'] and ds[0]['id']==token and ds[0].get('staged') is True and ds[0].get('pinned') is False and ds[0].get('osname')==boot.get('osname'), '仅支持移除本次确认的、未固定且明确 staged 的单个待启动部署。')
            out('/usr/bin/rpm-ostree','cleanup','-p',timeout=100)
            _,after,now=deployment()
            need(now['id']==boot['id'] and not pending(after) and not any(d['id']==token for d in after),'未确认移除，请核对。')
            return '待启动部署已移除。当前部署未变化。'
        state=load(STATE)
        if op in ('compat','strict'):
            return game_on(op)
        if op=='game-off':
            return game_off()
        if op in ('app-trial','app-on'):
            return mask_app(op=='app-trial')
        if op=='app-off':
            return unmask_app()
        if op=='pause':
            return pause_timers(state)
        if op=='resume':
            return resume_timers(state)
        if op=='restore':
            msg=[game_off(),unmask_app(),resume_timers(state)]
            STATE.unlink(missing_ok=True)
            if BASE.exists() and not any(BASE.iterdir()):
                BASE.rmdir()
            return '\n'.join(msg)+'\n未撤销任何 Pin，也未移除部署。'
        raise RuntimeError('不支持的操作。')
