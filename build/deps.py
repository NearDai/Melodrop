import importlib.metadata as md, re, json, sys
from packaging.requirements import Requirement
roots = ["customtkinter", "yt-dlp", "yt-dlp-ejs", "pillow", "tkinterdnd2", "audio-separator", "torch", "onnxruntime",
         "onnx2torch", "pygame", "audioread", "soundfile", "numpy", "imageio-ffmpeg"]
env = {"python_version": "3.12", "sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
       "platform_machine": "AMD64", "implementation_name": "cpython", "extra": ""}
seen, out = set(), {}
def norm(n): return re.sub(r"[-_.]+", "-", n).lower()
stack = list(roots)
while stack:
    n = norm(stack.pop())
    if n in seen: continue
    seen.add(n)
    try: d = md.distribution(n)
    except md.PackageNotFoundError: print("MISSING", n, file=sys.stderr); continue
    out[n] = (d.metadata["Name"], d.version, str(d.locate_file("")))
    for r in d.requires or []:
        req = Requirement(r)
        if req.marker and not req.marker.evaluate(env): continue
        stack.append(req.name)
for k, v in sorted(out.items()): print(k, v[1], v[2])
json.dump(sorted(out), open("deps.json", "w"))
