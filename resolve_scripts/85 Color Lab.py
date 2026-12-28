# 85 Color Lab yukleyici: paneli her acilista "Library/Application Support/85 Color Lab" klasorundeki en yeni surumden calistirir.
import os
p = os.path.expanduser("~/Library/Application Support/85 Color Lab/Claude_Renk_Paneli.py")
exec(compile(open(p, encoding="utf-8").read(), p, "exec"))
