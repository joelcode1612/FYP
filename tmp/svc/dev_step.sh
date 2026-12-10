#!/bin/bash
# dump current screen: text lines + tappable bounds
MSYS_NO_PATHCONV=1 adb -s 22c9eedb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1
MSYS_NO_PATHCONV=1 adb -s 22c9eedb pull /sdcard/ui.xml tmp/svc/ui.xml >/dev/null 2>&1
python -c "
import re
s=open('tmp/svc/ui.xml',encoding='utf-8',errors='replace').read()
for m in re.finditer(r'<node[^>]*>',s):
    t=m.group(0)
    for attr in ('text','content-desc'):
        v=re.search(attr+r'=\"([^\"]*)\"',t)
        if v and v.group(1).strip():
            b=re.search(r'bounds=\"([^\"]*)\"',t)
            cl=re.search(r'class=\"([^\"]*)\"',t)
            print(f'{v.group(1)[:130]!r} {b.group(1) if b else \"\"} {(cl.group(1) if cl else \"\").split(\".\")[-1]}')
"
