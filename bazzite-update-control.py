#!/usr/bin/python3
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build import bundle
exec(compile(bundle(),'<bazzite-update-control>','exec'))
