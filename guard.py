"""Boot-time guard. Also shared by the local status view and admin actions."""
import json
import hashlib
import os
import stat
import subprocess as sp
import tempfile
import time
from pathlib import Path as P

BASE = P('/etc/bazzite-update-control')
RUN = P('/run/bazzite-update-control')
SYSTEM = P('/etc/systemd/system')
MANUAL = 'uupd-manual.service'
SERVICE = 'bazzite-update-control.service'
TIMERS = ('uupd.timer','rpm-ostreed-automatic.timer','bootc-fetch-apply-updates.timer')
MARK = P('/tmp/upgrade-installed')
TARGET = P('/usr/bin/steamos-update')
BACKEND = P('/usr/libexec/ogc/os-update')
WRAPPER = BASE/'guard.sh'
BOOT = P('/proc/sys/kernel/random/boot_id')
# Known-good versions on Bazzite Deck GNOME 45.20261125. Unknown = do not intervene.
BACKEND_SHA = 'e22f31a4773ed8dc794ee2b0bc62f4c628f420c09d61b854a2a80a0a837b97d2'
TARGET_SHA = '809c41814922b14d77f3269320dd9615628a1d6afebb2743de58c9bea1a264af'
STRICT = '''#!/usr/bin/bash
# Bazzite Update Control: this shim never invokes an installer.
case "$*" in
  --supports-duplicate-detection) exit 0 ;;
  check|'--enable-duplicate-detection check') exit 7 ;;
  *) echo 'OS installation blocked by Bazzite Update Control' >&2; exit 1 ;;
esac
'''


def need(ok, why):
    if not ok:
        raise RuntimeError(why)


def execute(*args, timeout=18, check=True):
    env = dict(PATH='/usr/bin:/usr/sbin', LC_ALL='C.UTF-8', HOME=os.environ.get('HOME','/'),
               SYSTEMD_COLORS='0', SYSTEMD_PAGER='cat', TERM='dumb')
    p = sp.run(args, capture_output=True, text=True, errors='replace', timeout=timeout, env=env)
    if check and p.returncode:
        raise RuntimeError((p.stderr or p.stdout or str(args[0])+' 失败')[-850:].strip())
    return p


def out(*args, **kw):
    return execute(*args, **kw).stdout.strip()


def ctl(*args, **kw):
    return out('/usr/bin/systemctl','--no-pager',*args,**kw)


def units(*names):
    fields = 'Id,ActiveState,UnitFileState,LoadState,Job,InvocationID,SubState'
    raw = ctl('show','-p',fields,*names,check=False)
    result = {}
    for part in raw.split('\n\n'):
        d = dict(line.split('=',1) for line in part.splitlines() if '=' in line)
        if 'Id' in d:
            result[d['Id']] = d
    for name in names:
        need(name in result and result[name].get('ActiveState'), '无法确认服务状态：'+name)
    return result


def deployment():
    data=json.loads(out('/usr/bin/rpm-ostree','status','--json',timeout=15))
    ds=data['deployments']
    boot=[d for d in ds if d.get('booted')]
    need(len(boot)==1 and 'transaction' in data and all(d.get('id') for d in ds),'无法识别 OSTree 部署。')
    return data,ds,boot[0]


def pending(ds):
    return not ds[0].get('booted') or any(d.get('staged') for d in ds)


def quiet(d):
    return d['ActiveState'] in ('inactive','failed') and not d.get('Job')


def idle(allow_pending=False):
    data,ds,boot=deployment()
    need(not data['transaction'] and all(quiet(v) for v in units(MANUAL,'uupd.service','rpm-ostreed-automatic.service','bootc-fetch-apply-updates.service').values()),
         '存在更新任务或排队中的服务。请等待完成后重试。')
    need(allow_pending or not pending(ds),'存在待启动部署。请先核对，暂不改变保护。')
    return ds,boot


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exists(p):
    return os.path.lexists(p)


def secure(p):
    s=p.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode & 0o022,'目录权限或类型异常：'+str(p))


def directory(p):
    if not exists(p):
        p.mkdir(mode=0o755)
        p.chmod(0o755)
    secure(p)


def fingerprint(p):
    s=p.lstat()
    return [s.st_dev,s.st_ino,s.st_mtime_ns,s.st_ctime_ns,s.st_size,s.st_uid,s.st_nlink]


def save(p, data):
    directory(p.parent)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        tmp=P(f.name)
        try:
            f.write((json.dumps(data,sort_keys=True)+'\n').encode()); f.flush()
            os.fchmod(f.fileno(),0o644); os.fsync(f.fileno())
            os.replace(tmp,p)
        finally:
            tmp.unlink(missing_ok=True)


def mask_info():
    return load(RUN/'trial.json') or load(BASE/'mask.json')


def same_mask(p,rec):
    if not rec or not p.is_symlink() or os.readlink(p)!='/dev/null':
        return False
    # /etc can acquire a new device number on reboot. Check inode, both
    # timestamps, link size, ownership and link count on the fixed path.
    return fingerprint(p)[1:]==rec['stamp'][1:] and (not rec['temporary'] or rec['boot']==BOOT.read_text().strip())


def load(p):
    if exists(p.parent):
        secure(p.parent)
    if not exists(p):
        return {}
    s=p.lstat()
    need(stat.S_ISREG(s.st_mode) and not s.st_mode & 0o022 and s.st_uid==0,'不可信的配置：'+str(p))
    return json.loads(p.read_text())


def create(p,text,mode=0o644):
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'w') as f:
        f.write(text); f.flush(); os.fchmod(fd,mode); os.fsync(fd)


def mount_ids():
    return [line.split()[0] for line in P('/proc/self/mountinfo').read_text().splitlines() if line.split()[4]==str(TARGET)]


def known_os():
    need('ID=bazzite' in P('/etc/os-release').read_text().splitlines(),'仅支持 Bazzite。')


def compatible():
    return (not mount_ids() and TARGET.is_file() and not TARGET.is_symlink() and digest(TARGET)==TARGET_SHA
            and BACKEND.is_file() and digest(BACKEND)==BACKEND_SHA
            and P('/etc/bazzite/fixups/first_steam_gamemode_boostrap').is_file()
            and all(P('/usr/bin',x).is_file() for x in ('uupd','jq')))


def owned_marker():
    meta=load(RUN/'marker.json')
    if not meta or not exists(MARK):
        return False
    s=MARK.lstat()
    return (stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and s.st_size<200
            and meta.get('boot')==BOOT.read_text().strip() and meta.get('stamp')==fingerprint(MARK)
            and MARK.read_text()==meta.get('content'))


def strict_active():
    rec=load(RUN/'mount.json')
    return bool(rec and mount_ids()==[rec.get('id')] and WRAPPER.is_file() and TARGET.samefile(WRAPPER)
                and WRAPPER.read_text()==STRICT and rec.get('boot')==BOOT.read_text().strip())


def remove_guard():
    if exists(RUN/'mount.json'):
        if mount_ids():
            need(strict_active(),'发现其他挂载，拒绝卸载。')
            out('/usr/bin/umount','--',str(TARGET))
            need(not mount_ids(),'挂载未完全解除。')
        (RUN/'mount.json').unlink()
    if exists(RUN/'marker.json'):
        if owned_marker():
            MARK.unlink()
        (RUN/'marker.json').unlink()


def activate(mode):
    need(mode in ('compat','strict'),'未知保护模式。')
    if mode=='strict' and strict_active():
        return '严格模式已生效。'
    need(compatible(),'更新接口与已验证版本不一致，或已有挂载。本次没有覆盖更新程序。')
    if mode=='compat':
        need(out('/usr/bin/findmnt','-n','-o','FSTYPE','-T','/tmp')=='tmpfs','/tmp 不是 tmpfs，跳过。')
        if exists(MARK):
            s=MARK.lstat()
            need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,'更新标记类型异常，拒绝操作。')
            if not owned_marker():
                return '已有外部标记，本次保留。下次完整开机将重新检查。'
        else:
            boot=BOOT.read_text().strip()
            tag='Bazzite-Update-Control '+boot+' '+os.urandom(12).hex()+'\n'
            create(MARK,tag)
            try:
                save(RUN/'marker.json',dict(boot=boot,stamp=fingerprint(MARK),content=tag))
            except Exception:
                if MARK.read_text()==tag:
                    MARK.unlink()
                raise
        need(owned_marker(),'无法验证标记身份。')
        return '兼容模式标记已验证。请重新进入游戏模式，等约 2–3 分钟。'
    need(WRAPPER.read_text()==STRICT and not WRAPPER.is_symlink(),'严格模式文件异常。')
    out('/usr/bin/mount','--bind',str(WRAPPER),str(TARGET))
    try:
        ids=mount_ids()
        need(len(ids)==1 and TARGET.samefile(WRAPPER),'无法验证挂载。')
        save(RUN/'mount.json',dict(id=ids[0],boot=BOOT.read_text().strip()))
        for args,expected in [(('--supports-duplicate-detection',),0),(('check',),7),(('--enable-duplicate-detection','check'),7)]:
            need(execute(str(TARGET),*args,check=False).returncode==expected,'严格模式接口验证失败。')
    except Exception:
        if TARGET.samefile(WRAPPER):
            out('/usr/bin/umount','--',str(TARGET))
            (RUN/'mount.json').unlink(missing_ok=True)
        raise
    return '已验证当前挂载及检查接口；仍需核对 Steam 下次检测。'


def locked():
    import fcntl
    directory(RUN)
    f=(RUN/'lock').open('a')
    try:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        f.close(); raise RuntimeError('另一个操作正在运行。')
    return f


def boot_action():
    known_os()
    with locked():
        mode=load(BASE/'mode.json').get('mode')
        if mode:
            idle()
            print(activate(mode))
