#!/usr/bin/python3
"""Deterministic packaging: one audited source tree, one offline desktop file."""
import base64,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def src(file):
    return (ROOT/file).read_text()

def wrap(source):
    compile(source,'<bazzite-update-control>','exec')
    b=base64.b64encode(zlib.compress(source.encode(),9)).decode()
    return "import zlib,base64;exec(zlib.decompress(base64.b64decode('"+b+"')))"

def bundle():
    guard=src('guard.py')
    boot=guard+'\nboot_action()\n'
    admin=guard+'\nBOOT_SOURCE='+repr(boot)+'\nUNIT_SOURCE='+repr(src('bazzite-update-control.service'))+'\n'+src('admin.py')+'''
import sys
try:
    need(len(sys.argv)==3,'参数错误。')
    print(admin(sys.argv[1],sys.argv[2]))
except Exception as e:
    print(str(e),file=sys.stderr)
    sys.exit(1)
'''
    return guard+'\nADMIN_CMD='+repr(wrap(admin))+'\n'+src('gui.py')+'\nif __name__=="__main__": sys.exit(main())\n'

def desktop():
    return '''#!/usr/bin/env xdg-open
[Desktop Entry]
Type=Application
Name=Bazzite Update Control
Name[zh_CN]=Bazzite 系统更新控制
Comment=Check OS status and manage Gaming Mode and manual updater protection
Comment[zh_CN]=按需检查系统版本，管理游戏模式更新提示与更新应用防误触
Exec=/usr/bin/python3 -I -B -c "'''+wrap(bundle())+'''" --gui
Icon=system-software-update
Terminal=false
Categories=Settings;
StartupNotify=false
'''

if __name__=='__main__':
    p=ROOT/'BazziteUpdateControl.desktop'
    p.write_text(desktop()); p.chmod(0o755)
