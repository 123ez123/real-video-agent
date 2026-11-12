#!/usr/bin/env python3
import importlib.metadata,json,shutil,subprocess
result={}
for pkg in ('yt-dlp','yt-dlp-ejs'):
 try:result[pkg]={'version':importlib.metadata.version(pkg)}
 except importlib.metadata.PackageNotFoundError:result[pkg]={'installed':False}
for name in ('ffmpeg','ffprobe','node','deno','aria2c'):
 path=shutil.which(name);item={'installed':bool(path),'path':path}
 if path:
  r=subprocess.run([path,'--version' if name in ('node','deno','aria2c') else '-version'],capture_output=True,text=True,timeout=10);item['version_line']=(r.stdout or r.stderr).splitlines()[0]
 result[name]=item
print(json.dumps(result,indent=2))
