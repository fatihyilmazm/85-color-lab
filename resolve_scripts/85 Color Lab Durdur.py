# 85 Color Lab Durdur: çalışan toplu renk işini durdurur. Resolve > Workspace > Scripts > 85 Color Lab Durdur.
# Panel şu anki klibi temiz bitirir, kalanlara dokunmaz.
import os
p = os.path.expanduser("~/Library/Application Support/85 Color Lab/durdur.istek")
open(p, "w").write("durdur")
