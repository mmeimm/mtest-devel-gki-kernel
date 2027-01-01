#!/usr/bin/env python3
import pathlib, shutil, subprocess, struct, hashlib, os, json, sys
B=pathlib.Path.home()/"workspace/rembrandt-linux73"
W=B/"work-pack"; OUT=B/"out"; OUT.mkdir(exist_ok=True)
def log(*a): print(*a,flush=True)
def lst(p): return [l.strip() for l in pathlib.Path(p).read_text().splitlines() if l.strip() and not l.startswith('#')]
mods_src=W/"modules/modules"
allko={p.name:p for p in mods_src.glob("*.ko")}
sysko=set(lst(W/"gki-system-ko.txt"))
pool_names=sorted(((set(allko)-sysko)|{"zram.ko","zsmalloc.ko"})-{"lan743x.ko"})  # lan743x: ptp_schedule_worker not exported by GKI ptp.ko
log(f"pool vendor modules: {len(pool_names)} (543 - {len(sysko)} system_dlkm signed + zram/zsmalloc unprotected)")
# stripped copies
strip_dir=W/"stripped"; 
if strip_dir.exists(): shutil.rmtree(strip_dir)
strip_dir.mkdir()
for n in pool_names: shutil.copy2(allko[n],strip_dir/n)
subprocess.run(["llvm-strip-23","--strip-debug"]+[str(strip_dir/n) for n in pool_names],check=True)
log(f"stripped total MiB {sum((strip_dir/n).stat().st_size for n in pool_names)/1048576:.1f} (unstripped {sum(allko[n].stat().st_size for n in pool_names)/1048576:.1f})")
# depmod over pool with GKI System.map
kver="6.12.92-android16-6-g7cc745542612-4k"
dep_root=W/"depmod-root"
if dep_root.exists(): shutil.rmtree(dep_root)
dep_mod=dep_root/"lib/modules"/kver; dep_mod.mkdir(parents=True)
for n in pool_names: os.symlink(strip_dir/n,dep_mod/n)
for aux in ("modules.order","modules.builtin","modules.builtin.modinfo"):
    src=W/"gki"/aux
    if src.exists(): shutil.copy2(src,dep_mod/aux)
    else: (dep_mod/aux).write_bytes(b"")
r=subprocess.run(["depmod","-b",str(dep_root),"-F",str(W/"gki/System.map"),kver],capture_output=True,text=True)
log("depmod rc",r.returncode); log(r.stderr.strip()[:4000])
deps={}
for line in (dep_mod/"modules.dep").read_text().splitlines():
    if ":" not in line: continue
    left,right=line.split(":",1); name=pathlib.Path(left.strip()).name
    deps[name]=[pathlib.Path(x).name for x in right.split()]
def closure(roots):
    seen=set(); stack=list(roots)
    while stack:
        c=stack.pop()
        if c not in seen and c in deps:
            seen.add(c); stack.extend(deps[c])
    return seen
rename={"fan53870.ko":"fan53870-ldo.ko","wl2868c.ko":"wl2868c-regulator.ko","mediatek-drm.ko":"mediatek_drm_v1.ko","mtk-swpm-perf-arm-pmu.ko":"mtk-swpm-perf-arm-pmu-legacy.ko","xhci-mtk-hcd.ko":"xhci-mtk-hcd-v2.ko"}
drop={"gpu_plaid.ko","mi-memory.ko","regmap-spmi.ko","mtk-mmc-autok.ko"}
def mapped(names):
    out=[]
    for n in names:
        m=rename.get(n,n)
        if n in drop or m not in pool_names: continue
        if m not in out: out.append(m)
    return out
stock_ko=[l.split('/')[-1] for l in lst(B/"stock/stock-ko-list.txt")]
ramdisk_seed=[n for n in mapped(stock_ko) if n not in ("cfg80211.ko","mac80211.ko")]  # depend on system_dlkm rfkill/libarc4; load from vendor_dlkm stage2
ramdisk_set=closure(ramdisk_seed)|set(ramdisk_seed)
log(f"ramdisk seed {len(ramdisk_seed)} closure {len(ramdisk_set)} extras {sorted(ramdisk_set-set(ramdisk_seed))}")
stock_load_unique=list(dict.fromkeys(lst(B/"stock/modules.load")))
ramdisk_load=[n for n in mapped(stock_load_unique) if n not in ("cfg80211.ko","mac80211.ko")]+[n for n in sorted(ramdisk_set) if n not in mapped(stock_load_unique)]
stock_rec_unique=list(dict.fromkeys(lst(B/"stock/modules.load.recovery")))
ramdisk_rec=[n for n in mapped(stock_rec_unique) if n not in ("cfg80211.ko","mac80211.ko")]+[n for n in ramdisk_load if n not in mapped(stock_rec_unique)]
# odm_dlkm: manifest list intersect pool
odm_seed=[n for n in lst(B/"manifest/devices/soc/mt6895/dlkm/odm_dlkm/modules.txt") if n in pool_names]
odm_set=closure(odm_seed)|set(odm_seed)
odm_load=[n for n in lst(B/"manifest/devices/soc/mt6895/dlkm/odm_dlkm/modules.load") if n in odm_set]
odm_load+=[n for n in sorted(odm_set) if n not in odm_load]
# vendor_dlkm: everything else in pool (files), load = PR modules.load mapped + manifest vendor_dlkm load, filtered to files present, excluding ramdisk-only? keep duplicates allowed: files = pool - odm-only? 
vendor_files=sorted(set(pool_names)-set(odm_set))  # odm set gets own partition; overlap with ramdisk duplicated as in stock scheme
# ensure odm deps also in vendor if needed by vendor load? closure already in odm; vendor load entries in odm_set will load from odm_dlkm via modprobe search path
vendor_load=[]
for n in mapped(lst(W/"PR-modules.load"))+lst(B/"manifest/devices/soc/mt6895/dlkm/vendor_dlkm/modules.load"):
    if n in pool_names and n not in vendor_load and n not in ramdisk_load:
        vendor_load.append(n)
log(f"ramdisk {len(ramdisk_set)} load {len(ramdisk_load)} rec {len(ramdisk_rec)}")
log(f"vendor_dlkm files {len(vendor_files)} load {len(vendor_load)}")
log(f"odm_dlkm files {len(odm_set)} load {len(odm_load)} {sorted(odm_set)}")
log(f"accounted pool {len(set(ramdisk_set)|set(vendor_files)|set(odm_set))}/{len(pool_names)}")
for name,s in [("ramdisk",ramdisk_set),("vendor_dlkm",vendor_files),("odm_dlkm",odm_set)]:
    log(name,"stripped MiB",round(sum((strip_dir/n).stat().st_size for n in s)/1048576,1))
json.dump({"ramdisk":sorted(ramdisk_set),"ramdisk_load":ramdisk_load,"ramdisk_recovery":ramdisk_rec,"vendor_dlkm_files":vendor_files,"vendor_dlkm_load":vendor_load,"odm_dlkm_files":sorted(odm_set),"odm_dlkm_load":odm_load},open(W/"distribution.json","w"),indent=1)
# modules.dep/alias filtered per set
def dep_lines(s,prefix="/lib/modules/"):
    lines=[]
    for n in sorted(s):
        ds=[prefix+d for d in deps.get(n,[]) if d in s]
        lines.append(prefix+n+":"+(" "+" ".join(ds) if ds else ""))
    return "\n".join(lines)+"\n"
alias=(dep_mod/"modules.alias").read_text() if (dep_mod/"modules.alias").exists() else ""
# ---- ramdisk cpio rebuild preserving stock entries ----
data=(B/"stock/vendor_ramdisk.cpio").read_bytes(); off=0; entries=[]
while off+110<=len(data):
    hdr=data[off:off+110]; assert hdr[:6]==b'070701'
    f=[int(hdr[6+i*8:14+i*8],16) for i in range(13)]
    ino,mode,uid,gid,nlink,mtime,filesize,dmaj,dmin,rmaj,rmin,namesize,check=f
    name=data[off+110:off+110+namesize-1].decode()
    doff=(off+110+namesize+3)&~3
    entries.append(dict(name=name,mode=mode,uid=uid,gid=gid,nlink=nlink,mtime=mtime,ino=ino,dmaj=dmaj,dmin=dmin,rmaj=rmaj,rmin=rmin,content=data[doff:doff+filesize]))
    off=(doff+filesize+3)&~3
    if name=="TRAILER!!!": break
log(f"stock cpio entries {len(entries)}")
new_entries=[]; inserted=False
for e in entries:
    n=e["name"]
    if n.startswith("lib/modules/") and n.endswith(".ko"):
        if not inserted:
            for ko in sorted(ramdisk_set):
                new_entries.append(dict(name=f"lib/modules/{ko}",mode=0o100644,uid=0,gid=0,nlink=1,mtime=0,ino=0,dmaj=3,dmin=1,rmaj=0,rmin=0,content=(strip_dir/ko).read_bytes()))
            inserted=True
        continue
    if n=="lib/modules/modules.load": e=dict(e,content=("\n".join(ramdisk_load)+"\n").encode())
    elif n=="lib/modules/modules.load.recovery": e=dict(e,content=("\n".join(ramdisk_rec)+"\n").encode())
    elif n=="lib/modules/modules.dep": e=dict(e,content=dep_lines(ramdisk_set).encode())
    elif n=="lib/modules/modules.alias": e=dict(e,content=alias.encode())
    new_entries.append(e)
def write_cpio(entries,path):
    out=bytearray(); ino=300000
    for e in entries:
        name=e["name"].encode()+b"\x00"; content=e["content"]
        ino+=1
        fields=[ino,e["mode"],e["uid"],e["gid"],e["nlink"],e["mtime"],len(content),e["dmaj"],e["dmin"],e["rmaj"],e["rmin"],len(name),0]
        out+=b"070701"+"".join(f"{x:08x}" for x in fields).encode()+name
        out+=b"\x00"*((-(110+len(name)))%4)+content+b"\x00"*((-len(content))%4)
    path.write_bytes(bytes(out)); return len(out)
cpio_path=W/"vendor_ramdisk-6.12.cpio"; sz=write_cpio(new_entries,cpio_path)
log(f"new cpio {sz} entries {len(new_entries)}")
# LZ4 legacy
lz4_path=W/"vendor_ramdisk-6.12.lz4"
# LZ4 legacy frame via liblz4 (lz4 CLI disappeared from host): magic + 8MiB blocks
import ctypes
lib=ctypes.CDLL("liblz4.so.1")
raw=cpio_path.read_bytes(); out=bytearray(struct.pack("<I",0x184C2102))
for i in range(0,len(raw),8*1024*1024):
    chunk=raw[i:i+8*1024*1024]; bound=lib.LZ4_compressBound(len(chunk))
    dst=ctypes.create_string_buffer(bound)
    n=lib.LZ4_compress_HC(chunk,dst,len(chunk),bound,9)
    assert n>0
    out+=struct.pack("<I",n)+dst.raw[:n]
lz4_path.write_bytes(bytes(out))
log(f"lz4 legacy {lz4_path.stat().st_size}")
# verify roundtrip
dec=bytearray(); off=4; comp=lz4_path.read_bytes()
while off<len(comp):
    sz=struct.unpack_from("<I",comp,off)[0]; off+=4
    dst=ctypes.create_string_buffer(8*1024*1024)
    n=lib.LZ4_decompress_safe(comp[off:off+sz],dst,sz,8*1024*1024); assert n>0
    dec+=dst.raw[:n]; off+=sz
log("lz4 roundtrip match",hashlib.sha256(bytes(dec)).hexdigest()==hashlib.sha256(raw).hexdigest(),len(dec))
# ---- vendor_boot assemble ----
stock=(pathlib.Path.home()/"workspace/user/files/vendor_boot_2_pv7t.img").read_bytes()
page=4096; ramdisk=lz4_path.read_bytes()
fmt='<8sIIIII2048sI16sIIQIIII'; v=list(struct.unpack_from(fmt,stock,0))
dtb_size=v[10]; dtb_off_old=page+((v[5]+page-1)//page)*page; dtb=stock[dtb_off_old:dtb_off_old+dtb_size]
v[5]=len(ramdisk)
header=struct.pack(fmt,*v); header=header+b"\x00"*(page-len(header))
def pad(b): return b+b"\x00"*((-(len(b)))%page)
img=bytearray(header+pad(ramdisk)+pad(dtb))
table_off=len(img)
entry=struct.pack('<III32s16I',len(ramdisk),0,1,b"",*([0]*16))
img+=pad(entry)
vbmeta_off=len(img)
# AVB vbmeta (algorithm NONE) with hash descriptor + fingerprint property, replicating stock layout
salt=hashlib.sha256(b"rembrandt-6.12-vendor_boot"+ramdisk[:4096]).digest()
digest=hashlib.sha256(salt+bytes(img)).digest()
pname=b"vendor_boot"
hash_desc=struct.pack('>QQQ32sIIII60s',2,132+len(pname)+len(salt)+len(digest)-16,len(img),b"sha256",len(pname),len(salt),len(digest),0,b"")+pname+salt+digest
hash_desc+=b"\x00"*((-len(hash_desc))%8)
key=b"com.android.build.vendor_boot.fingerprint"; val=b"Xiaomi/rembrandt/rembrandt:16/android16-6.12-2026-09_r16/6.12.92:user/release-keys"
prop_desc=struct.pack('>QQQQ',0,16+len(key)+1+len(val)+1,len(key),len(val))+key+b"\x00"+val+b"\x00"
prop_desc+=b"\x00"*((-len(prop_desc))%8)
descriptors=hash_desc+prop_desc
aux_size=((len(descriptors)+63)//64)*64
aux=descriptors+b"\x00"*(aux_size-len(descriptors))
dsize=len(descriptors)
vbmeta_header=struct.pack('>4sIIQQIQQQQQQQQQQQII48s80s',b"AVB0",1,0,0,aux_size,0,0,0,0,0,dsize,0,dsize,0,0,dsize,0,0,0,b"avbtool 1.2.0",b"")
assert len(vbmeta_header)==256,len(vbmeta_header)
vbmeta=vbmeta_header+aux
img+=vbmeta
original_size=len(img)
# pad to partition size 64MiB, footer last 64 bytes
part=67108864
assert original_size+64<=part,original_size
img+=b"\x00"*(part-64-len(img))
footer=struct.pack('>4sIIIIQQQ',b"AVBf",1,0,0,original_size,vbmeta_off,len(vbmeta),0)
# footer format: magic, major, minor, original_image_size(u64), vbmeta_offset(u64), vbmeta_size(u64), reserved 28
footer=struct.pack('>4sIIQQQ28s',b"AVBf",1,0,original_size,vbmeta_off,len(vbmeta),b"")
assert len(footer)==64
img+=footer
(OUT/"vendor_boot-6.12.img").write_bytes(bytes(img))
log(f"vendor_boot {len(img)} vbmeta_off {vbmeta_off} original {original_size} sha256 {hashlib.sha256(bytes(img)).hexdigest()}")
# ---- dlkm staging + erofs ----
def build_dlkm(name,files,load):
    root=W/f"{name}-root"
    if root.exists(): shutil.rmtree(root)
    md=root/"lib/modules"; md.mkdir(parents=True)
    for n in files: shutil.copy2(strip_dir/n,md/n)
    (md/"modules.load").write_text("\n".join(load)+"\n")
    (md/"modules.dep").write_text(dep_lines(set(files),prefix=f"/{name}/lib/modules/"))
    (md/"modules.alias").write_text(alias)
    (root/"etc").mkdir(exist_ok=True)
    img_path=OUT/f"{name}.img"
    r=subprocess.run([str(W/"erofs-pkg/usr/bin/mkfs.erofs"),"-zlz4","-L",name,"--all-root","-T","0",str(img_path),str(root)],capture_output=True,text=True)
    log(name,"mkfs.erofs rc",r.returncode,r.stdout.strip()[-500:],r.stderr.strip()[-500:])
    log(name,img_path.stat().st_size,hashlib.sha256(img_path.read_bytes()).hexdigest())
build_dlkm("vendor_dlkm",vendor_files,vendor_load)
build_dlkm("odm_dlkm",sorted(odm_set),odm_load)
# copy official boot/system_dlkm
for src,dst in [("boot-lz4.img","boot-lz4.img"),("system_dlkm.erofs.img","system_dlkm.erofs.img")]:
    shutil.copy2(W/"gki"/src,OUT/dst); log(dst,(OUT/dst).stat().st_size,hashlib.sha256((OUT/dst).read_bytes()).hexdigest())
log("DONE")
