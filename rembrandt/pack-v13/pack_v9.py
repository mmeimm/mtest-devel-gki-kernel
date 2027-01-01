import sys, struct, hashlib, subprocess, os
sys.path.insert(0,'/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *
LOG=[]
def log(*a):
    s=" ".join(str(x) for x in a); print(s); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
PKG="/home/hatch/workspace/your_files/rembrandt-612-first-flash"
V8=f"{PKG}/vendor_boot-6.12-v8.img"
OUT="/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/vendor_boot-6.12-v9.img"
d=open(V8,'rb').read()
log("=== rembrandt v9 pack (only image/package, no flashing) ===")
log("v8",V8,"sha256",sha(d),"size",len(d))
assert d[:8]==b'VNDRBOOT'
ver,page=struct.unpack_from("<II",d,8)
ram_size,=struct.unpack_from("<I",d,24)
header_size,dtb_size=struct.unpack_from("<II",d,2096)
log(f"v8 header ver={ver} page={page} ramdisk_size={ram_size} header_size={header_size} dtb_size={dtb_size}")
assert (ver,page,header_size)==(4,4096,2128)
ram_off=page
dtb_off=page+((ram_size+page-1)//page)*page
entry_size,entry_off=struct.unpack_from(">II",d,dtb_off+32)
log(f"v8 dtb_off={dtb_off} dtb table entry size={entry_size} offset={entry_off}")
assert entry_off==64
fdt_v8=d[dtb_off+64:dtb_off+64+entry_size]
root,hdr=parse_fdt(fdt_v8)
log("v8 base nodes",sum(1 for _ in walk(root)),"fdt size",len(fdt_v8))
# snapshot for diff
def snap(r): return {n.path():dict(n.props) for n in walk(r)}
before=snap(root)
intended=set()  # (path,prop)
def set_cells(path,prop,vals,note=""):
    n=find(root,path); assert n is not None,path
    old=n.get(prop); n.set(prop,pack_cells(vals)); intended.add((path,prop))
    log(f"SET {path} {prop}: {fmt(old)} -> <{' '.join(str(v) if v<0x10000000 else hex(v) for v in vals)}> {note}")
    assert cells(n.get(prop))==[v&0xffffffff for v in vals]
def copy_twin(path,under,hyphen=None):
    hyphen=hyphen or under.replace('_','-')
    n=find(root,path); assert n is not None,path
    src=n.get(under); assert src is not None,(path,under)
    old=n.get(hyphen); n.set(hyphen,bytes(src)); intended.add((path,hyphen))
    log(f"TWIN {path} {under} -> {hyphen}: {fmt(src)} (was {fmt(old)})")
    assert n.get(hyphen)==src

log("--- 1. MUST-FIX wrong values (decimal originals from DT log table) ---")
set_cells("/soc/dramc@10230000","crystal-freq",[52])
set_cells("/soc/dramc@10230000","pll-id",[1292,256,8])
set_cells("/soc/dramc@10230000","mr4-rg",[144,65535,0])
set_cells("/soc/dramc@10230000","shu-lv",[1292,196608,16])
set_cells("/soc/dramc@10230000","shu-of",[2304])
set_cells("/soc/dramc@10230000","ckdiv4-ca",[3700,4,2,3700,4,2])
set_cells("/soc/dramc@10230000","pll-md",[2372,256,8,2372,256,8],"add")
for p in ["/soc/mml_aal0@1f807000","/soc/mml_aal1@1f808000"]:
    set_cells(p,"sram-curve-base",[4608]); set_cells(p,"sram-his-base",[1536])
set_cells("/spmi@1c804000","irq-event-en",[0x80000000,0,0,0,0])
set_cells("/soc/cq_dma@10212000","clocks",[37,6],"37=infracfg_ao")
set_cells("/soc/i2c@11280000/mt6375@34/auxadc","isink-load-supply",[121],"121=ISINK_LOAD")

log("--- 2. mmqos commons/larbs-supply (log values) ---")
set_cells("/soc/interconnect","mediatek,commons-supply",[150,0,151,0])
set_cells("/soc/interconnect","mediatek,larbs-supply",[161,0,179,0,162,0,180,0,181,0,163,0,164,0,165,0,182,0,166,0,167,0,168,0,183,0,169,0,184,0,185,0,186,0,187,0,188,0,86,0,189,0,170,0,190,0,171,0,141,0,191,0,172,0,192,0,173,0,174,0])

log("--- 3. hyphen twins subset SCP/VCP/CCCI/audio/clkbuf/mml event-* (raw copy underscore) ---")
for u in ["core_0","core_nums","mbox_count","send_table","recv_table","scp_feature_tbl","secure_dump","secure_dump_size","scp_hwvoter","scp_mem_key","scp_mem_tbl"]:
    copy_twin("/soc/scp@1c700000",u)
for u in ["fmeter_clksys","ulposc_clksys","scp_clk_ctrl"]:
    copy_twin("/soc/scp_dvfs",u)
for u in ["core_0","core_nums","mbox_count","send_table","recv_table","vcp_mem_tbl"]:
    copy_twin("/soc/vcp@1ec00000",u)
# CCCI
for u in ["mediatek,md_generation","mediatek,ap_plat_info","mediatek,mdhif_type","mediatek,cldma_capability","mediatek,power_flow_config","mediatek,srclken_o1","mediatek,offset_epon_md1","md_vmodem","md_vsram","md_vdigrf"]:
    copy_twin("/soc/mddriver",u)
for u in ["mediatek,dpmaif_ver","mediatek,dpmaif_cap"]:
    copy_twin("/soc/dpmaif@10014000",u)
copy_twin("/soc/ccifdriver@10209000","mediatek,sram_size")
# MD1: underscore src_pin only in stock overlay (base node has phandle only); use log literal values
for p,vals in [("/soc/MD1_SIM1_HOT_PLUG_EINT",[0,1]),("/soc/MD1_SIM2_HOT_PLUG_EINT",[1,2])]:
    n=find(root,p); log(f"CHECK {p} base props={[k for k,v in n.props]} (src_pin underscore in overlay only)")
    set_cells(p,"src-pin",vals,"log literal, underscore in overlay")
# audio
copy_twin("/soc/adsp_core0@1e020000","feature_control_bits")
copy_twin("/soc/adsp_core1@1e090000","feature_control_bits")
copy_twin("/soc/adspsys@1e000000","core_num")
snd=find(root,"/snd_audio_dsp")
for k,v in list(snd.props):
    if k.startswith("mtk_dsp_") or k=="swdsp_smartpa_process_enable":
        copy_twin("/snd_audio_dsp",k)
for u in ["scp_ultra_dl_memif_id","scp_ultra_ul_memif_id"]:
    copy_twin("/snd_scp_ultra",u)
for u in ["prefer_mode","mode_size","block_size"]:
    copy_twin("/audio_sram@1e102000",u)
# clkbuf
copy_twin("/soc/clock_buffer_ctrl","srclken_rc")
# mml event-*
for n in list(walk(root)):
    if n.name.startswith("mml_"):
        for k,v in list(n.props):
            if k.startswith("event_"):
                copy_twin(n.path(),k)
log("--- 3b. disp_mdp_aal dre30/aal (U4, node check first) ---")
for p in ["/soc/disp_mdp_aal@1400c000","/soc/disp_mdp_aal@1440c000"]:
    n=find(root,p); assert n is not None
    log(f"CHECK {p} compatible={fmt(n.get('compatible'))} props={[k for k,v in n.props]}")
    assert b"mt6895-dmdp-aal" in n.get("compatible")
    set_cells(p,"mtk-dre30-support",[1]); set_cells(p,"mtk-aal-support",[1])

log("--- 4. genpd domain39: delete APU iommu power-domains (U2) ---")
scpsys=find(root,"/soc/power-controller@1c001000")
log("scpsys phandle",cells(scpsys.get("phandle")))
for p in ["/soc/iommu@19010000","/soc/iommu@19015000"]:
    n=find(root,p); pd=cells(n.get("power-domains"))
    log(f"CHECK {p} compatible={fmt(n.get('compatible'))} power-domains={pd} mediatek,apu_power={cells(n.get('mediatek,apu_power'))}")
    assert pd==[cells(scpsys.get("phandle"))[0],39],pd
    assert n.delete("power-domains")==1; intended.add((p,"power-domains"))
    log(f"DELETE {p} power-domains (was <{pd[0]} 39>); mediatek,apu_power kept")

# diff audit
after=snap(root)
diffs=[]
for path in sorted(set(before)|set(after)):
    b,a=before.get(path,{}),after.get(path,{})
    for k in sorted(set(b)|set(a)):
        if b.get(k)!=a.get(k): diffs.append((path,k))
log(f"DT diff v8->v9: {len(diffs)} props changed/added/deleted; intended {len(intended)}")
assert set(diffs)==intended, (set(diffs)^intended)
log("DT diff == intended set: PASS")

fdt_v9=build_fdt(root,hdr)
log("v9 base FDT size",len(fdt_v9),"sha256",sha(fdt_v9))
# readback
r2,h2=parse_fdt(fdt_v9)
assert snap(r2)==after
log("FDT rebuild+reparse semantic equal: PASS")

log("--- 5. ramdisk modules.load / modules.load.recovery ---")
# extract cpio via lz4 CLI (legacy)
open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk.lz4","wb").write(d[ram_off:ram_off+ram_size])
subprocess.run(["lz4","-dc","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk.lz4"],stdout=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v8.cpio","wb"),check=True)
cpio=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v8.cpio","rb").read()
entries=[]; pos=0
while pos<len(cpio):
    assert cpio[pos:pos+6]==b'070701'
    f=[int(cpio[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
    size,namesize=f[6],f[11]
    name=cpio[pos+110:pos+110+namesize-1].decode()
    hdr_end=(pos+110+namesize+3)&~3
    entries.append([name,f,cpio[hdr_end:hdr_end+size]])
    pos=(hdr_end+size+3)&~3
    if name=='TRAILER!!!': break
log("cpio entries",len(entries),"size",len(cpio))
files={e[0]:e[2] for e in entries}
def edit_load(fn):
    lines=files[fn].decode().splitlines()
    orig=list(lines)
    log(f"{fn}: {len(lines)} lines")
    for k in ["clk-disable-unused.ko","mtk-pm-domain-disable-unused.ko"]:
        assert lines.count(k)==1,(fn,k)
        lines.remove(k); log(f"  delete {k} (was line {orig.index(k)+1})")
    assert lines.count("mt6368-regulator.ko")==1 and lines.count("mt6363-regulator.ko")==1
    lines.remove("mt6368-regulator.ko")
    lines.insert(lines.index("mt6363-regulator.ko")+1,"mt6368-regulator.ko")
    log(f"  mt6368-regulator {orig.index('mt6368-regulator.ko')+1} -> {lines.index('mt6368-regulator.ko')+1} (after mt6363 at {lines.index('mt6363-regulator.ko')+1})")
    zi,zs=lines.index("zram.ko"),lines.index("zsmalloc.ko")
    if zi<zs:
        lines[zi],lines[zs]=lines[zs],lines[zi]
        log(f"  zram/zsmalloc swapped: zsmalloc {lines.index('zsmalloc.ko')+1} before zram {lines.index('zram.ko')+1}")
    else:
        log(f"  zsmalloc already before zram ({zs+1}<{zi+1}), kept (target order, no swap-back)")
    assert lines.index("zsmalloc.ko")<lines.index("zram.ko")
    assert len(lines)==len(orig)-2
    return ("\n".join(lines)+"\n").encode(),lines
new_load,load_lines=edit_load("lib/modules/modules.load")
new_rec,rec_lines=edit_load("lib/modules/modules.load.recovery")
changed=[]
out=bytearray()
for name,f,data in entries:
    nd=data
    if name=="lib/modules/modules.load": nd=new_load
    elif name=="lib/modules/modules.load.recovery": nd=new_rec
    if nd!=data: changed.append(name)
    f2=list(f); f2[6]=len(nd)
    out+=b'070701'+b"".join(b"%08x"%x for x in f2)
    nb=name.encode()+b"\0"; out+=nb; out+=b"\0"*((- (110+len(nb)))%4)
    out+=nd; out+=b"\0"*((-len(nd))%4)
log("cpio changed entries",changed)
assert changed==["lib/modules/modules.load","lib/modules/modules.load.recovery"]
open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9.cpio","wb").write(out)
log("v9 cpio size",len(out),"sha256",sha(bytes(out)))
subprocess.run(["lz4","-9","-l","-f","-q","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9.cpio","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9.lz4"],check=True)
ram_v9=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9.lz4","rb").read()
log("v9 ramdisk lz4-legacy size",len(ram_v9),"magic",ram_v9[:4].hex(),"sha256",sha(ram_v9))
assert ram_v9[:4]==bytes.fromhex("02214c18")
# decompress roundtrip
subprocess.run(["lz4","-dc","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9.lz4"],stdout=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9-rt.cpio","wb"),check=True)
assert open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/ramdisk-v9-rt.cpio","rb").read()==bytes(out)
log("lz4 legacy roundtrip: PASS")

log("--- 6. repack vendor_boot v9 ---")
dtb_table=bytearray(d[dtb_off:dtb_off+64])  # dtbo header 32 + entry 32
new_dtb_size=64+len(fdt_v9)
struct.pack_into(">I",dtb_table,4,new_dtb_size)   # total_size
struct.pack_into(">I",dtb_table,32,len(fdt_v9))   # entry dt_size
struct.pack_into(">I",dtb_table,36,64)            # entry dt_offset
header=bytearray(d[:page])
struct.pack_into("<I",header,24,len(ram_v9))      # vendor_ramdisk_size
struct.pack_into("<I",header,2096,2128)           # header_size
struct.pack_into("<I",header,2100,new_dtb_size)   # dtb_size
img=bytearray()
img+=header; assert len(img)==page
img+=ram_v9; img+=b"\0"*((-len(ram_v9))%page)
img+=dtb_table; img+=fdt_v9
assert len(img)<=64*1024*1024
img+=b"\0"*(64*1024*1024-len(img))
open(OUT,"wb").write(img)
log("v9 img",OUT,"size",len(img),"sha256",sha(bytes(img)))
log(f"header_size=2128 page=4096 ramdisk_size={len(ram_v9)} dtb_size={new_dtb_size} dtb entry offset=64 entry size={len(fdt_v9)}")

log("--- verify: readback final v9 img ---")
v=open(OUT,'rb').read()
assert len(v)==67108864 and v[:8]==b'VNDRBOOT'
assert struct.unpack_from("<II",v,8)==(4,4096)
rs,=struct.unpack_from("<I",v,24); hs,ds=struct.unpack_from("<II",v,2096)
log(f"readback ver=4 page=4096 ramdisk_size={rs} header_size={hs} dtb_size={ds}")
assert hs==2128
doff=page+((rs+page-1)//page)*page
es,eo=struct.unpack_from(">II",v,doff+32)
log(f"readback dtb_off={doff} entry size={es} offset={eo} fdt_magic={v[doff+eo:doff+eo+4].hex()}")
assert eo==64 and v[doff+eo:doff+eo+4]==bytes.fromhex("d00dfeed")
rv,_=parse_fdt(v[doff+eo:doff+eo+es])
checks=[
 ("/soc/dramc@10230000","crystal-freq",[52]),("/soc/dramc@10230000","pll-id",[1292,256,8]),
 ("/soc/dramc@10230000","mr4-rg",[144,65535,0]),("/soc/dramc@10230000","shu-lv",[1292,196608,16]),
 ("/soc/dramc@10230000","shu-of",[2304]),("/soc/dramc@10230000","ckdiv4-ca",[3700,4,2,3700,4,2]),
 ("/soc/dramc@10230000","pll-md",[2372,256,8,2372,256,8]),
 ("/soc/mml_aal0@1f807000","sram-curve-base",[4608]),("/soc/mml_aal0@1f807000","sram-his-base",[1536]),
 ("/soc/mml_aal1@1f808000","sram-curve-base",[4608]),("/soc/mml_aal1@1f808000","sram-his-base",[1536]),
 ("/spmi@1c804000","irq-event-en",[0x80000000,0,0,0,0]),
 ("/soc/cq_dma@10212000","clocks",[37,6]),
 ("/soc/i2c@11280000/mt6375@34/auxadc","isink-load-supply",[121]),
 ("/soc/interconnect","mediatek,commons-supply",[150,0,151,0]),
 ("/soc/disp_mdp_aal@1400c000","mtk-dre30-support",[1]),("/soc/disp_mdp_aal@1400c000","mtk-aal-support",[1]),
 ("/soc/disp_mdp_aal@1440c000","mtk-dre30-support",[1]),("/soc/disp_mdp_aal@1440c000","mtk-aal-support",[1]),
]
for p,k,exp in checks:
    got=cells(find(rv,p).get(k)); assert got==exp,(p,k,got,exp); log(f"  OK {p} {k}=<{ ' '.join(hex(x) if x>=0x10000000 else str(x) for x in got)}>")
larbs=cells(find(rv,"/soc/interconnect").get("mediatek,larbs-supply"))
assert larbs==[161,0,179,0,162,0,180,0,181,0,163,0,164,0,165,0,182,0,166,0,167,0,168,0,183,0,169,0,184,0,185,0,186,0,187,0,188,0,86,0,189,0,170,0,190,0,171,0,141,0,191,0,172,0,192,0,173,0,174,0]
log("  OK /soc/interconnect mediatek,larbs-supply 60 cells exact")
for p in ["/soc/iommu@19010000","/soc/iommu@19015000"]:
    assert find(rv,p).get("power-domains") is None
    assert cells(find(rv,p).get("mediatek,apu_power"))==[202]
    log(f"  OK {p} power-domains absent, mediatek,apu_power=<202> kept")
# hyphen twins raw-equal underscore in readback
twin_count=0
for (p,k) in intended:
    if k in ("src-pin",): continue
    # twins are those where underscore variant exists in v8 snapshot
    under=None
    for cand in [k.replace('-','_')]:
        if cand in before.get(p,{}): under=cand
    if under and before[p].get(k)!=before[p].get(under):
        assert find(rv,p).get(k)==find(rv,p).get(under),(p,k)
        twin_count+=1
log(f"  OK hyphen twins raw-equal underscore: {twin_count} props")
# regulator compatible in base
for p,exp in [("/spmi@1c804000/pmic@4/regulators",b"mediatek,mt6363-regulator"),("/spmi@1c804000/second_pmic@5/regulators",b"mediatek,mt6368-regulator")]:
    assert exp in find(rv,p).get("compatible"); log(f"  OK {p} compatible={fmt(find(rv,p).get('compatible'))}")
open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/base-v9.dtb","wb").write(v[doff+eo:doff+eo+es])

log("--- verify: fdtoverlay merge stock dtbo ---")
stock_overlay="/home/hatch/workspace/rembrandt-linux73/stock/rembrandt-stock.dtb"
r=subprocess.run(["fdtoverlay","-i","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/base-v9.dtb","-o","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/merged-v9.dtb",stock_overlay],capture_output=True,text=True)
log("fdtoverlay rc",r.returncode,r.stderr.strip())
assert r.returncode==0
merged=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/merged-v9.dtb","rb").read()
rm,_=parse_fdt(merged)
log("merged size",len(merged),"nodes",sum(1 for _ in walk(rm)))
for p,exp in [("/spmi@1c804000/pmic@4/regulators",b"mediatek,mt6363-regulator"),("/spmi@1c804000/second_pmic@5/regulators",b"mediatek,mt6368-regulator")]:
    assert exp in find(rm,p).get("compatible"); log(f"  OK merged {p} compatible retained")
# phandle resolution scan on merged
phandles=set()
for n in walk(rm):
    v_=n.get("phandle")
    if v_ and len(v_)==4: phandles.add(cells(v_)[0])
log("merged phandles",len(phandles))
# specific new props resolve
for p,k in [("/soc/interconnect","mediatek,commons-supply"),("/soc/interconnect","mediatek,larbs-supply"),("/soc/cq_dma@10212000","clocks"),("/soc/i2c@11280000/mt6375@34/auxadc","isink-load-supply")]:
    vals=cells(find(rm,p).get(k)); firsts=vals[::2] if "supply" in k or k=="clocks" else vals
    assert all(x in phandles for x in firsts),(p,k,vals)
    log(f"  OK merged {p} {k} phandles resolve {firsts}")
# generic unresolved *-supply first cell (compare known pre-existing)
unres=[]
for n in walk(rm):
    for k,v_ in n.props:
        if k.endswith("-supply") and len(v_)>=4:
            x=cells(v_)[0]
            if x not in phandles: unres.append((n.path(),k,hex(x)))
log("merged unresolved *-supply first-cell:",unres)
log("(pre-existing known: /soc/irtx_pwm pwm-supply bogus in stock overlay, per DT log)")

log("--- verify: modules.load files + dep closure ---")
# re-extract ramdisk from final img
open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/final-ramdisk.lz4","wb").write(v[page:page+rs])
subprocess.run(["lz4","-dc","/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/final-ramdisk.lz4"],stdout=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/final.cpio","wb"),check=True)
fc=open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/final.cpio","rb").read(); assert fc==bytes(out)
fentries=[]; pos=0
while pos<len(fc):
    f=[int(fc[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
    size,namesize=f[6],f[11]; name=fc[pos+110:pos+110+namesize-1].decode()
    hdr_end=(pos+110+namesize+3)&~3; fentries.append((name,fc[hdr_end:hdr_end+size])); pos=(hdr_end+size+3)&~3
    if name=='TRAILER!!!': break
ffiles=dict(fentries)
dep={}
for line in ffiles["lib/modules/modules.dep"].decode().splitlines():
    if ":" in line:
        a,b=line.split(":",1); dep[os.path.basename(a.strip())]=[os.path.basename(x) for x in b.split()]
for fn in ["lib/modules/modules.load","lib/modules/modules.load.recovery"]:
    lines=ffiles[fn].decode().splitlines()
    missing=[l for l in lines if f"lib/modules/{l}" not in ffiles]
    log(f"{fn}: {len(lines)} lines, missing files={missing}")
    assert not missing
    assert "clk-disable-unused.ko" not in lines and "mtk-pm-domain-disable-unused.ko" not in lines
    assert lines.index("mt6368-regulator.ko")==lines.index("mt6363-regulator.ko")+1
    assert lines.index("zsmalloc.ko")<lines.index("zram.ko")
    log(f"  mt6363@{lines.index('mt6363-regulator.ko')+1} mt6368@{lines.index('mt6368-regulator.ko')+1} zsmalloc@{lines.index('zsmalloc.ko')+1} zram@{lines.index('zram.ko')+1}")
    # dep closure: transitive deps present as files in ramdisk
    seen=set(); stack=list(lines); absent=[]
    while stack:
        m=stack.pop()
        if m in seen: continue
        seen.add(m)
        if f"lib/modules/{m}" not in ffiles: absent.append(m)
        stack.extend(dep.get(m,[]))
    not_in_load=sorted(seen-set(lines))
    log(f"  dep closure: {len(seen)} modules reachable, absent files={absent}, dep-pull not in load={not_in_load}")
    assert not absent
log("removed-from-load ko files retained:",[k for k in ["lib/modules/clk-disable-unused.ko","lib/modules/mtk-pm-domain-disable-unused.ko"] if k in ffiles])
log("ALL CHECKS PASS")
log("v9 sha256",sha(v))
open("/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack/pack-core.log","w").write("\n".join(LOG)+"\n")
