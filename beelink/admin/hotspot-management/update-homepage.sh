#!/bin/bash
set -euo pipefail
ip=$(ssh beelink "cd /opt/stacks/uhg-vm && ./vmssh 'grep ^LAN_IP= /etc/uhg-lan.env'" </dev/null | cut -d= -f2)
[[ "$ip" =~ ^[0-9.]+$ ]]
url="http://$ip:8088/"
curl -fsS --noproxy '*' --max-time 5 "$url" -o /dev/null
test "$(curl -sS --noproxy '*' --max-time 5 -o /dev/null -w '%{http_code}' "${url}api/status")" = 401
ssh beelink "cd /opt/stacks/uhg-vm && python3 - '$url'" <<'PY'
import os, pathlib, shutil, subprocess, sys, tempfile, time
p = pathlib.Path('/opt/admin/homepage/services.yaml')
original = p.read_text()
prefix = '    - Hotspot Gateway:\n        href: '
assert original.count(prefix) == 1
old = original.split(prefix)[1].splitlines()[0]
if old == sys.argv[1]:
    sys.exit(0)
assert old == 'http://127.0.0.1:18088/'
new = original.replace(prefix + old, prefix + sys.argv[1])
subprocess.run(['docker','exec','-i','admin-homepage','node','-e','''
const yaml=require("js-yaml"),fs=require("fs"),assert=require("assert");
const before=yaml.load(fs.readFileSync("/app/config/services.yaml","utf8"));
const after=yaml.load(fs.readFileSync(0,"utf8"));
before.find(g=>g["Local admin"])["Local admin"].find(t=>t["Hotspot Gateway"])["Hotspot Gateway"].href=process.argv[1];
assert.deepStrictEqual(before,after);
''',sys.argv[1]], input=new, text=True, check=True)
with tempfile.NamedTemporaryFile(dir=p.parent, mode='w', delete=False) as f:
    f.write(new)
shutil.copymode(p,f.name)
assert p.read_text() == original
shutil.copyfile(p,'homepage-before-lan-'+str(int(time.time()))+'.yaml')
os.replace(f.name,p)
PY
echo "$url"
