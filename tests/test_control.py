import base64
import json
import os
import subprocess as sp
import sys
import tempfile
import types
import unittest
import zlib
from pathlib import Path as P
from unittest.mock import Mock, patch

ROOT=P(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import build


def decode(cmd):
    return zlib.decompress(base64.b64decode(cmd.split("'")[1])).decode()


def unit(state='disabled',status='inactive',load='loaded'):
    return dict(LoadState=load,ActiveState=status,UnitFileState=state,Job='')


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=P(tmp.name)
        self.app=a=types.ModuleType('app')
        exec(build.bundle(),vars(a))
        self.admin=b=types.ModuleType('admin')
        exec(decode(a.ADMIN_CMD).split('\nimport sys\ntry:')[0],vars(b))
        for m in [a,b]:
            m.BASE=self.root/'etc'; m.RUN=self.root/'run';m.SYSTEM=self.root/'system'
            m.MODE=m.BASE/'mode.json';m.STATE=m.BASE/'state.json'
            m.MARK=self.root/'upgrade-installed';m.BOOT=self.root/'boot-id';m.BOOT.write_text('abc')
            m.WRAPPER=m.BASE/'guard.sh';m.TARGET=self.root/'steamos-update'
            m.UNIT=m.SYSTEM/m.SERVICE;m.BOOTPY=m.BASE/'boot.py'
            m.known_os=lambda:None;m.compatible=lambda:True;m.mount_ids=lambda:[]
            m.execute=Mock(side_effect=AssertionError('unexpected command'))
            m.ctl=Mock(side_effect=AssertionError('unexpected systemctl'))
            m.out=Mock(side_effect=AssertionError('unexpected query'))
            m.secure=lambda p:None
        b.SYSTEM.mkdir(); b.RUN.mkdir()
        # In test directories stand in for uid 0 with the current test runner.
        for name in ('load','assert_owned','owned_marker'):
            fn=getattr(b,name)
            import inspect
            src=build.src('guard.py') if name!='assert_owned' else build.src('admin.py')
            chunk='def '+name+src.split('def '+name,1)[1].split('\ndef ',1)[0]
            exec(chunk.replace('s.st_uid==0','s.st_uid==os.getuid()'),vars(b))
        self.boot={'id':'default-b.0','booted':True,'pinned':False,'version':'45','osname':'default'}
        self.other={'id':'default-c.0','booted':False,'pinned':True,'version':'45','osname':'default'}

    def test_desktop_deterministic_and_admin_matches(self):
        f=ROOT/'BazziteUpdateControl.desktop'
        self.assertEqual(f.read_text(),build.desktop())
        self.assertEqual(decode(f.read_text().split(' -c "')[1]),build.bundle())
        self.assertEqual(self.admin.BOOT_SOURCE,build.src('guard.py')+'\nboot_action()\n')
        self.assertEqual(self.admin.UNIT_SOURCE,build.src('bazzite-update-control.service'))
        self.assertIn('Before=display-manager.service',self.admin.UNIT_SOURCE)
        self.assertTrue(os.access(f,os.X_OK))

    def test_shim_exit_contract(self):
        # Only a sandboxed copy of the generated deny-only shim is executed.
        f=self.root/'shim';f.write_text(self.admin.STRICT);f.chmod(0o755)
        for args,rc in [([],1),(['garbage'],1),(['--enable-duplicate-detection'],1),(['--supports-duplicate-detection'],0),(['check'],7),(['--enable-duplicate-detection','check'],7)]:
            self.assertEqual(sp.run([f]+args,capture_output=True).returncode,rc)

    def test_external_and_symlink_preserved(self):
        b=self.admin;b.out=Mock(return_value='tmpfs');b.MARK.touch()
        self.assertIn('外部',b.activate('compat'));b.remove_guard();self.assertTrue(b.MARK.exists())
        b.MARK.unlink();b.MARK.symlink_to(self.root/'missing')
        with self.assertRaises(RuntimeError): b.activate('compat')
        self.assertTrue(b.MARK.is_symlink())

    def test_marker_rollback_and_touch(self):
        b=self.admin;b.out=Mock(return_value='tmpfs')
        b.activate('compat');self.assertTrue(b.owned_marker());b.remove_guard();self.assertFalse(b.MARK.exists())
        b.activate('compat');os.utime(b.MARK,ns=(1,1));self.assertFalse(b.owned_marker());b.remove_guard();self.assertTrue(b.MARK.exists())

    def test_reboot_owner_identity(self):
        b=self.admin;b.out=Mock(return_value='tmpfs');b.activate('compat');b.BOOT.write_text('def')
        self.assertFalse(b.owned_marker());b.remove_guard();self.assertTrue(b.MARK.exists())

    def test_unknown_version_noop(self):
        b=self.admin;b.compatible=lambda:False
        with self.assertRaises(RuntimeError): b.activate('compat')
        self.assertFalse(b.MARK.exists());b.out.assert_not_called()

    def test_compat_enable_boot_restore(self):
        b=self.admin;b.out=Mock(return_value='tmpfs');b.ctl=Mock()
        b.units=lambda n:{n:unit('enabled') if b.UNIT.exists() else unit(load='not-found')}
        b.game_on('compat');self.assertEqual(b.load(b.MODE)['mode'],'compat');self.assertTrue(b.owned_marker())
        b.remove_guard();b.idle=Mock();b.boot_action();self.assertTrue(b.owned_marker())
        b.game_off();self.assertFalse(b.MARK.exists());self.assertFalse(b.UNIT.exists());self.assertFalse(b.MODE.exists())

    def test_guard_refuses_preexisting_unit(self):
        b=self.admin;b.UNIT.write_text('third party')
        with self.assertRaises(RuntimeError): b.game_on('compat')
        self.assertEqual(b.UNIT.read_text(),'third party');b.ctl.assert_not_called()

    def test_strict_fails_closed_on_foreign_mount(self):
        b=self.admin;b.save(b.RUN/'mount.json',{'id':'3','boot':'abc'});b.mount_ids=lambda:['4']
        with self.assertRaises(RuntimeError): b.remove_guard()
        b.out.assert_not_called()

    def test_strict_bad_probe_rolls_back(self):
        b=self.admin;b.BASE.mkdir();b.WRAPPER.write_text(b.STRICT);mounted=[]
        def mount(prog,*args):
            if prog=='/usr/bin/mount':os.link(b.WRAPPER,b.TARGET);mounted.append('4')
            elif prog=='/usr/bin/umount':b.TARGET.unlink();mounted.clear()
            else:self.fail(prog)
        b.out=mount;b.mount_ids=lambda:mounted;b.execute=Mock(return_value=sp.CompletedProcess([],9))
        with self.assertRaises(RuntimeError):b.activate('strict')
        self.assertFalse(mounted);self.assertFalse((b.RUN/'mount.json').exists())

    def test_masks(self):
        b=self.admin;b.mask_path=lambda t:self.root/('trial' if t else 'persist')
        b.units=lambda n:{n:unit('static',load='masked' if any(b.mask_path(t).is_symlink() for t in (True,False)) else 'loaded')}
        def ctl(*args):
            if args[0]=='mask':b.mask_path('--runtime' in args).symlink_to('/dev/null')
        b.ctl=ctl
        for temporary in (True,False):
            b.mask_app(temporary);self.assertTrue(b.mask_path(temporary).is_symlink())
            if temporary:self.assertFalse(b.BASE.exists())
            b.unmask_app();self.assertFalse(b.mask_path(temporary).is_symlink())
        b.mask_app(False);p=b.mask_path(False);p.unlink();p.symlink_to('/elsewhere')
        with self.assertRaises(RuntimeError):b.unmask_app()
        self.assertTrue(p.is_symlink())

    def test_timer_restore_originals_only(self):
        b=self.admin;t=b.TIMERS;states={t[0]:unit('enabled','active'),t[1]:unit(),t[2]:unit('disabled','active')};state={}
        b.units=lambda *ns:{n:states[n] for n in ns}
        def ctl(action,n):
            self.assertNotEqual(n,t[1]);d=states[n]
            if action in ('enable','disable'):d['UnitFileState']=action+'d'
            else:d['ActiveState']='active' if action=='start' else 'inactive'
        b.ctl=ctl;b.pause_timers(state);b.pause_timers(state)
        self.assertEqual(state['timers'],{t[0]:[True,True],t[2]:[False,True]});b.resume_timers(state)
        self.assertEqual(states[t[0]],unit('enabled','active'));self.assertEqual(states[t[2]],unit('disabled','active'))

    def test_busy_and_pending(self):
        b=self.admin;b.units=lambda *ns:{n:unit() for n in ns}
        b.deployment=lambda:({'transaction':['Upgrade']},[self.boot],self.boot)
        with self.assertRaises(RuntimeError):b.idle()
        b.deployment=lambda:({'transaction':None},[self.other,self.boot],self.boot)
        with self.assertRaises(RuntimeError):b.idle()
        self.assertEqual(b.idle(True)[1],self.boot)

    def test_pin_by_exact_id(self):
        b=self.admin;b.out=Mock();b.deployment=lambda:({},[self.boot,dict(self.other,pinned=False)],self.boot)
        b.pin_action('unpin',self.other['id'],[self.boot,self.other],self.boot)
        b.out.assert_called_once_with('/usr/bin/ostree','admin','pin','--unpin','1')
        with self.assertRaises(RuntimeError):b.pin_action('unpin','stale',[self.boot,self.other],self.boot)

    def test_recovery_guards(self):
        b=self.admin;b.idle=lambda *a:([self.other,self.boot],self.boot);b.units=lambda n:{n:unit()}
        with patch.object(os,'geteuid',return_value=0):
            with self.assertRaises(RuntimeError):b.admin('discard',self.other['id'])
            with self.assertRaises(RuntimeError):b.admin('cancel','stale')
            with self.assertRaises(RuntimeError):b.admin('not-a-command')
        b.out.assert_not_called();b.ctl.assert_not_called()

    def test_discard_only_staged(self):
        b=self.admin;staged=dict(self.other,pinned=False,staged=True)
        b.idle=lambda *a:([staged,self.boot],self.boot);b.deployment=lambda:({},[self.boot],self.boot);b.out=Mock()
        with patch.object(os,'geteuid',return_value=0):
            with self.assertRaises(RuntimeError):b.admin('discard','stale')
            b.admin('discard',staged['id'])
        b.out.assert_called_once_with('/usr/bin/rpm-ostree','cleanup','-p',timeout=100)

    def test_check_only(self):
        a=self.app
        for code,raw,err,expected in [(0,'true','','检测到'),(77,'false','','无可用'),(1,'','network failed','出错'),(77,'false','timeout','出错'),(0,'garbled','','无法确认')]:
            a.execute=Mock(return_value=sp.CompletedProcess([],code,raw,err));self.assertIn(expected,a.manual_check());a.execute.assert_called_once_with('/usr/bin/uupd','update-check',timeout=100,check=False)

    def test_no_elevation_on_cancel(self):
        a=self.app;a.elevate=Mock();a.confirm=lambda *a:False
        for op in ('compat','strict','game-off','app-on','pause','restore','pin'):
            a.act(op,[self.boot],self.boot,{})
        a.elevate.assert_not_called()

    def test_gui_navigation_read_only(self):
        a=self.app;a.snapshot=lambda:('header','info',[self.boot],self.boot,{})
        a.viewer=Mock();a.choose=Mock(side_effect=['verify','game','verify','app','verify','auto','verify','pins','verify','recovery','verify',None]);a.elevate=Mock()
        with patch.object(os,'geteuid',return_value=1000):a.gui()
        self.assertEqual(a.viewer.call_count,6);a.elevate.assert_not_called();a.execute.assert_not_called()

    def display_sample(self):
        a = self.app
        self.boot.update({'container-image-reference':'ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-deck-gnome:stable',
                          'requested-packages':['python3-uinput'], 'osname':'default'})
        self.other.update(osname='default')
        a.deployment=lambda:({'transaction':None},[self.boot,self.other],self.boot)
        states={k:unit() for k in a.UNIT_NAMES}
        states[a.MANUAL]=unit('static')
        a.units=lambda *names:states
        a.out=Mock(return_value='* default b.0\n  default c.0 (rollback)')
        a.steam_session=lambda:('', '未找到当前用户的 Steam 日志')
        return states

    def test_status_fields_are_labelled(self):
        a=self.app; self.display_sample()
        summary,detail,*_=a.snapshot()
        for key in ('系统版本：45','当前部署固定：否','系统更新事务：空闲','待启动部署：无',
                    '游戏模式更新检测：未屏蔽','更新 App 防误触：未开启','后台更新计时器：未启用'):
            self.assertIn(key,summary)
        for key in ('【系统信息】','系统名称：Bazzite Deck GNOME','系统分支：Stable','当前内核：',
                    '【系统部署】','回退部署：45（部署 ID：c.0）','默认启动项：仍为当前部署',
                    '【更新保护】','游戏模式安装拦截：未拦截','【更新服务】','启动设置：按需启动（static）',
                    '运行状态：未运行（inactive）','【Steam 最近一次检测】','可用更新数量：未记录',
                    '【部署明细】','分层软件包：python3-uinput','完整部署 ID：default-b.0'):
            self.assertIn(key,detail)
        a.execute.assert_not_called()

    def test_protection_is_not_the_same_as_startup(self):
        a=self.app;states=self.display_sample();a.MARK.touch();a.owned_marker=lambda:False
        summary,detail,*_=a.snapshot()
        self.assertIn('临时标记生效',summary);self.assertIn('开机保护：未启用',summary)
        self.assertIn('本次开机仍可能跳过检查',detail)
        a.MARK.unlink();a.load=lambda p:{'mode':'compat'};states[a.SERVICE]=unit('enabled')
        summary,detail,*_=a.snapshot()
        self.assertIn('开机保护：已启用',summary);self.assertIn('游戏模式更新检测：未屏蔽',summary)
        self.assertIn('游戏模式安装拦截：未拦截',detail)
        a.compatible=lambda:False
        self.assertIn('游戏模式更新检测：无法确认',a.snapshot()[1])

    def test_pending_is_not_rollback(self):
        a=self.app;states=self.display_sample();states[a.MANUAL]=unit('static','activating')
        staged=dict(self.other,staged=True,id='default-new.0',version='46')
        a.deployment=lambda:({'transaction':['Upgrade']},[staged,self.boot,self.other],self.boot)
        summary,detail,*_=a.snapshot()
        self.assertIn('更新 App 手动任务正在运行或排队',summary)
        self.assertIn('系统更新事务：进行中（Upgrade）',detail)
        self.assertIn('待启动部署：46',detail);self.assertIn('回退部署：45',detail)
        self.assertNotIn('回退部署：46',detail)
        a.out=Mock(side_effect=RuntimeError('no access'))
        self.assertIn('回退部署：未确认',a.snapshot()[1])

    def test_steam_fields_incomplete_and_parse_error(self):
        a=self.app
        raw='''[01:02] YieldingCheckForUpdateSteamClient: update check success: available:0
[01:02] YieldingCheckForUpdateOS: Command 'check' returned: 0
[01:02] YieldingCheckForUpdateOS: update available to version parse error'''
        partial=a.steam_report(raw)
        self.assertIn('客户端更新：无可用更新',partial)
        self.assertIn('系统更新结果：有更新，但未解析出版本号',partial)
        self.assertIn('可用更新数量：未记录',partial)
        final=a.steam_report(raw+'\n[01:03] CSystemManagerCheckForUpdateJob: nAvailable=1 nRestartPendingCount=0')
        self.assertIn('检测时间：01:03',final);self.assertIn('可用更新数量：1',final);self.assertIn('待重启数量：0',final)
        self.assertIn('不代表已联网',a.steam_report('[1] YieldingCheckForUpdateOS: Command abc returned: 7'))

    def test_log_summary_and_raw_have_distinct_headings(self):
        a=self.app; a.steam_session=lambda:('[1] YieldingCheckForUpdateOS: Command abc returned: 7','')
        a.execute=Mock(return_value=sp.CompletedProcess([],0,'journal entry',''))
        text=a.logs()
        for label in ('【Steam 最近一次检测】','系统更新返回值：7','【Steam 原始日志】','returned: 7','【本次开机的更新服务日志】','journal entry'):
            self.assertIn(label,text)

    def test_notifications_and_cli_match(self):
        a=self.app; self.display_sample();a.viewer=Mock();a.choose=Mock(side_effect=['verify',None]);a.elevate=Mock()
        from contextlib import redirect_stdout
        from io import StringIO
        buf=StringIO()
        with patch.object(os,'geteuid',return_value=1000):a.gui()
        with patch.object(sys,'argv',['buc','status']), redirect_stdout(buf):a.main()
        self.assertEqual(a.viewer.call_args.args[1],buf.getvalue().rstrip())
        a.elevate.assert_not_called()

    def test_steam_current_session(self):
        a=self.app;folder=self.root/'.local/share/Steam/logs';folder.mkdir(parents=True)
        p=folder/'systemmanager.txt';p.write_text('[1] Client version: V1\n[1] YieldingCheckForUpdateOS: Command abc returned: 0\n[2] Client version: V2\n[2] YieldingCheckForUpdateOS: Command abc returned: 7\n[2] CSystemManagerCheckForUpdateJob: nAvailable=0 nRestartPendingCount=0\n')
        with patch.object(P,'home',return_value=self.root):
            out=a.steam_log();self.assertIn('returned: 7',out);self.assertNotIn('returned: 0',out);self.assertIn('nAvailable=0',out)

if __name__=='__main__':unittest.main()
