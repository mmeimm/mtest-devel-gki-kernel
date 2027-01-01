#!/usr/bin/env python3
import pathlib, shutil, subprocess, struct, hashlib, os, json, gzip, ctypes, sys
B=pathlib.Path.home()/"workspace/rembrandt-linux73"; W=B/"work-pack"; OUT=B/"out"
def log(*a): print(*a,flush=True)
page=4096
def pad(b): return b+b"\x00"*((-len(b))%page)
def sha(b): return hashlib.sha256(b).hexdigest()

# ---------- 1. boot-6.12.img ----------
# official init_boot not in kernel CI build 16901051 (init_boot.img/init_boot-lz4.img 404);
# fallback: current-device generic ramdisk verbatim.
kernel_lz4=(W/"boot-a/boot-lz4-kernel.bin").read_bytes()
assert kernel_lz4[:4]==struct.pack("<I",0x184C2102), kernel_lz4[:4].hex()
lib=ctypes.CDLL("liblz4.so.1")
raw=bytearray(); off=4
while off<len(kernel_lz4):
    sz=struct.unpack_from("<I",kernel_lz4,off)[0]; off+=4
    dst=ctypes.create_string_buffer(8*1024*1024)
    n=lib.LZ4_decompress_safe(kernel_lz4[off:off+sz],dst,sz,8*1024*1024); assert n>0
    raw+=dst.raw[:n]; off+=sz
log(f"kernel lz4 {len(kernel_lz4)} -> raw {len(raw)} arm64magic {bytes(raw[56:60]).hex()} sha256 {sha(bytes(raw))}")
kernel_gz=gzip.compress(bytes(raw),compresslevel=9,mtime=0)
log(f"kernel gzip {len(kernel_gz)} head {kernel_gz[:4].hex()}")
ramdisk=(W/"boot-a/boot_a-ramdisk.bin").read_bytes()
log(f"ramdisk (current-device generic, LZ4 legacy) {len(ramdisk)} sha256 {sha(ramdisk)}")
os_version=(12<<25)  # 12.0.0, patch 2000-00, matches current boot_a 0x18000000
fmt="<8sIIII4II1536sI"
header=struct.pack(fmt,b"ANDROID!",len(kernel_gz),len(ramdisk),os_version,1584,0,0,0,0,4,b"",0)
assert len(header)==1584
img=pad(header)+pad(kernel_gz)+pad(ramdisk)
log(f"boot-6.12.img size {len(img)} capacity 67108864 fits {len(img)<=67108864} headroom {67108864-len(img)}")
assert len(img)<=67108864
(OUT/"boot-6.12.img").write_bytes(img)
log(f"boot-6.12.img sha256 {sha(img)}")

# ---------- 2. vendor_dlkm += 111 signed system_dlkm modules ----------
dist=json.load(open(W/"distribution.json"))
sysko=[l.strip() for l in (W/"gki-system-ko.txt").read_text().splitlines() if l.strip()]
log(f"signed system_dlkm modules {len(sysko)}")
vendor_files=[n for n in dist["vendor_dlkm_files"] if n not in sysko]
vendor_load=[n for n in dist["vendor_dlkm_load"] if n not in sysko]
log(f"base vendor_dlkm files {len(vendor_files)} load {len(vendor_load)} (signed stripped for idempotent rerun)")
dup=[n for n in sysko if n in vendor_files]
add=[n for n in sysko if n not in vendor_files]
log(f"already in vendor_dlkm (keep existing copy): {dup}")
log(f"adding signed modules: {len(add)}")
new_files=sorted(set(vendor_files)|set(add))
# depmod over full merged set (vendor pool stripped + signed) with GKI System.map
kver="6.12.92-android16-6-g7cc745542612-4k"
dep_root=W/"depmod-root2"
if dep_root.exists(): shutil.rmtree(dep_root)
dep_mod=dep_root/"lib/modules"/kver; dep_mod.mkdir(parents=True)
for n in new_files:
    src=(W/"stripped"/n) if (W/"stripped"/n).exists() else (W/"gki-system"/n)
    assert src.exists(), n
    os.symlink(src,dep_mod/n)
for aux in ("modules.builtin","modules.builtin.modinfo"):
    shutil.copy2(W/"gki"/aux,dep_mod/aux)
(dep_mod/"modules.order").write_bytes(b"")
r=subprocess.run(["depmod","-b",str(dep_root),"-F",str(W/"gki/System.map"),kver],capture_output=True,text=True)
log("depmod rc",r.returncode)
log("depmod stderr:",r.stderr.strip()[:4000] if r.stderr.strip() else "(none)")
deps={}
for line in (dep_mod/"modules.dep").read_text().splitlines():
    if ":" in line:
        l,rr=line.split(":",1); deps[pathlib.Path(l.strip()).name]=[pathlib.Path(x).name for x in rr.split()]
# unresolved check: every dep of a load module must be in vendor_files or ramdisk or odm or builtin
ramdisk_set=set(dist["ramdisk"]); odm_set=set(dist["odm_dlkm_files"])
avail=set(new_files)|ramdisk_set|odm_set
unres={n:[d for d in deps.get(n,[]) if d not in avail] for n in new_files}
unres={k:v for k,v in unres.items() if v}
log(f"unresolved deps in merged vendor_dlkm: {unres if unres else 'none'}")
# modules.load: preserve existing curated order; insert signed modules (dep-first) before earliest dependent
order=list(vendor_load)
signed_order=[]; state={}
def visit2(n):
    if state.get(n)==2: return
    state[n]=1
    for d in deps.get(n,[]):
        if d in add: visit2(d)
    state[n]=2; signed_order.append(n)
for n in add: visit2(n)
for n in signed_order:
    if n in order: continue
    pos=len(order)
    for i,m in enumerate(order):
        if n in deps.get(m,[]): pos=i; break
    order.insert(pos,n)
log(f"vendor_dlkm load {len(vendor_load)} -> {len(order)}; existing relative order preserved: {[n for n in order if n in vendor_load]==vendor_load}")
log(f"cfg80211 pos {order.index('cfg80211.ko')} rfkill pos {order.index('rfkill.ko') if 'rfkill.ko' in order else 'n/a'} mac80211 pos {order.index('mac80211.ko')}")
# build erofs
root=W/"vendor_dlkm-root2"
if root.exists(): shutil.rmtree(root)
md=root/"lib/modules"; md.mkdir(parents=True)
for n in new_files:
    src=(W/"stripped"/n) if (W/"stripped"/n).exists() else (W/"gki-system"/n)
    shutil.copy2(src,md/n)
(md/"modules.load").write_text("\n".join(order)+"\n")
prefix="/vendor_dlkm/lib/modules/"
s=set(new_files)
(md/"modules.dep").write_text("".join(f"{prefix}{n}:"+(" "+" ".join(prefix+x for x in deps.get(n,[]) if x in s) if [x for x in deps.get(n,[]) if x in s] else "")+"\n" for n in sorted(s)))
alias=(dep_mod/"modules.alias").read_text() if (dep_mod/"modules.alias").exists() else ""
(md/"modules.alias").write_text(alias)
(root/"etc").mkdir(exist_ok=True)
img_path=OUT/"vendor_dlkm.img"
r=subprocess.run([str(W/"erofs-pkg/usr/bin/mkfs.erofs"),"-zlz4","-U","11111111-2222-3333-4444-555555555555","-L","vendor_dlkm","--all-root","-T","0",str(img_path),str(root)],capture_output=True,text=True)
log("mkfs.erofs rc",r.returncode,r.stdout.strip()[-300:],r.stderr.strip()[-300:])
data=img_path.read_bytes()
log(f"vendor_dlkm.img files {len(new_files)} load {len(order)} size {len(data)} sha256 {sha(data)}")
dist["vendor_dlkm_files"]=new_files; dist["vendor_dlkm_load"]=order
dist["system_dlkm_merged_signed"]=add
json.dump(dist,open(W/"distribution.json","w"),indent=1)
log("distribution.json updated")
