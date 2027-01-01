#!/usr/bin/env python3
"""rembrandt 6.12 v12 pack: P1 supply twins + interrupt-names (pure add) + ramdisk softdep cleanup. No flashing."""
import sys, struct, hashlib, subprocess, pathlib, zipfile, shutil, os
sys.path.insert(0, '/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *
B = pathlib.Path('/home/hatch/workspace/rembrandt-linux73')
W = B/'work-pack'; V12 = W/'v12-pack'; V11 = W/'v11-pack'
PKG = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
LOG=[]
def log(*a):
    s=' '.join(str(x) for x in a); print(s,flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(cmd, **kw):
    r=subprocess.run(cmd,capture_output=True,text=True,**kw)
    log('RUN',' '.join(cmd),'rc',r.returncode, (r.stderr or '').strip()[-300:])
    assert r.returncode==0, (cmd, r.stderr)
    return r

log('=== rembrandt v12 pack (only image/package, no flashing) ===')
log('evidence: logs/preflight-v12-a.log (P1 list) + v12-b (pinctrl no must-fix) + v12-c (order no must-fix, optional softdep cleanup)')
v11=(PKG/'vendor_boot-6.12-v11.img').read_bytes()
log('v11 size',len(v11),'sha256',sha(v11)); assert v11[:8]==b'VNDRBOOT'
assert sha(v11)=='ff1b3b122a6ef2b58cf6e972f5fa59b9fd00960024129ba8681cd20b8208ebbe'
ver,page=struct.unpack_from('<II',v11,8)
ram_size,=struct.unpack_from('<I',v11,24)
header_size,dtb_size=struct.unpack_from('<II',v11,2096)
log(f'v11 header ver={ver} page={page} ramdisk_size={ram_size} header_size={header_size} dtb_size={dtb_size}')
assert (ver,page,header_size)==(4,4096,2128)
ram_off=page; dtb_off=page+((ram_size+page-1)//page)*page
entry_size,entry_off=struct.unpack_from('>II',v11,dtb_off+32)
log(f'dtb_off={dtb_off} entry size={entry_size} offset={entry_off}'); assert entry_off==64
fdt_v11=v11[dtb_off+64:dtb_off+64+entry_size]
assert fdt_v11==(V11/'base-v11.dtb').read_bytes()
root,hdr=parse_fdt(fdt_v11)
merged11,_=parse_fdt((V11/'merged-v11.dtb').read_bytes())
def snap(r): return {n.path():dict(n.props) for n in walk(r)}
before=snap(root); before_merged=snap(merged11)

# ---- phandle consistency: merged-v11 values must point at same node in base ----
EXPECT_PH={99:('/spmi@1c804000/pmic@4/regulators/VBUCK6','mt6363_vbuck6'),
101:('/spmi@1c804000/pmic@4/regulators/VBUCK1','mt6363_vbuck1'),
112:('/soc/dvfsrc@1c00f000/dvfsrc-vcore','dvfsrc-vcore'),
121:('/spmi@1c804000/pmic@4/regulators/ISINK_LOAD','mt6363_isink_load'),
226:('/ispdvfs/vmm-proxy','dvfs-vmm'),
254:('/spmi@1c804000/second_pmic@5/regulators/VUSB','mt6368_vusb'),
269:('/soc/i2c@11280000/mt6375@34/chg/otg','usb-otg-vbus'),
399:('/spmi@1c804000/second_pmic@5/regulators/VAUD18','mt6368_vaud18')}
for label,r in [('base-v11',root),('merged-v11',merged11)]:
    ph={}
    for n in walk(r):
        v=n.get('phandle')
        if v: ph[cells(v)[0]]=n
    for p,(path,rname) in sorted(EXPECT_PH.items()):
        n=ph.get(p); assert n is not None and n.path()==path,(label,p,n.path() if n else None)
        assert n.get('regulator-name')==(rname+'\0').encode(),(label,p,n.get('regulator-name'))
        log(f' OK phandle {label} <{p}> = {path} regulator-name={rname}')

# ---- P1 additions: (path, prop, value-bytes, source-note) ----
def C(v): return pack_cells([v])
def S(s): return (s+'\0').encode()
ADD=[]
def add(path,prop,val,note): ADD.append((path,prop,val,note))
add('/soc/mddriver','md-vmodem-supply',C(99),'copy md_vmodem-supply')
add('/soc/mddriver','md-vdigrf-supply',C(101),'copy md_vdigrf-supply')
add('/soc/mddriver','dvfsrc-vcore-supply',C(112),'ccci mandatory')
for p in ['/soc/dispsys_config@14000000','/soc/mmlsys_config@1f800000','/soc/jpgenc@17030000','/soc/jpgenc@17830000','/soc/vdec_gcon@16010000','/soc/venc_gcon@17000000','/soc/venc_gcon@17800000']:
    add(p,'mmdvfs-dvfsrc-vcore-supply',C(112),'mmdvfs twin of dvfsrc-vcore')
add('/soc/mdp@1f000000','isp-dvfsrc-vcore-supply',C(112),'copy mdp-dvfsrc-vcore-supply')
add('/camisp@1a000000','dvfsrc-vmm-supply',C(226),'copy dvfs-vmm-supply')
add('/seninf_top@1a010000','dvfs-vmm-supply',C(226),'copy dvfsrc-vmm-supply')
add('/spmi@1c804000/second_pmic@5/mt6368codec','reg_vaud18-supply',C(399),'VAUD18')
add('/spmi@1c804000/pmic@4/mt6363-auxadc','isink_load-supply',C(121),'ISINK_LOAD')
add('/soc/mmc@11240000','dvfsrc-vcore-supply',C(112),'optional')
add('/soc/ufshci@112b0000','dvfsrc-vcore-supply',C(112),'optional')
add('/soc/usb0@11201000','vbus-supply',C(269),'copy extcon_usb vbus')
add('/soc/usb1@11211000','vbus-supply',C(269),'copy extcon_usb vbus')
for p in ['/soc/usb0@11201000/xhci0@11200000','/soc/usb1@11211000/xhci1@11210000']:
    add(p,'vbus-supply',C(269),'xhci bulk copy extcon_usb vbus')
    add(p,'vusb33-supply',C(254),'xhci bulk copy usb vusb33')
add('/extcon_usb1','vbus-supply',C(269),'copy extcon_usb vbus')
for p in ['/soc/gce@1e980000','/soc/gce@1e990000']:
    add(p,'interrupt-names',S('mtk_cmdq'),'cmdq of_irq_get_byname')
for p in ['/soc/usb0@11201000','/soc/usb1@11211000']:
    add(p,'interrupt-names',S('device'),'mtu3 irq_byname_optional')
for p in ['/soc/usb0@11201000/xhci0@11200000','/soc/usb1@11211000/xhci1@11210000']:
    add(p,'interrupt-names',S('host'),'xhci irq_byname_optional')
assert len(ADD)==30, len(ADD)
# source-value cross-checks where a twin source already exists in base
SRC=[('/soc/mddriver','md_vmodem-supply',99),('/soc/mddriver','md_vdigrf-supply',101),
('/soc/dispsys_config@14000000','dvfsrc-vcore-supply',112),('/soc/mmlsys_config@1f800000','dvfsrc-vcore-supply',112),
('/soc/jpgenc@17030000','dvfsrc-vcore-supply',112),('/soc/jpgenc@17830000','dvfsrc-vcore-supply',112),
('/soc/mdp@1f000000','mdp-dvfsrc-vcore-supply',112),('/camisp@1a000000','dvfs-vmm-supply',226),
('/seninf_top@1a010000','dvfsrc-vmm-supply',226),('/extcon_usb','vbus-supply',269),
('/soc/usb0@11201000','vusb33-supply',254),('/soc/usb1@11211000','vusb33-supply',254)]
for path,prop,v in SRC:
    got=cells(find(root,path).get(prop)); assert got==[v],(path,prop,got)
    log(f' OK source {path} {prop}=<{v}>')
log(' NOTE vdec_gcon/venc_gcon x2 have no dvfsrc-vcore-supply source in base; value <112> is the dvfsrc-vcore regulator node itself (verified above)')
intended=set()
for path,prop,val,note in ADD:
    n=find(root,path); assert n is not None,path
    assert n.get(prop) is None,(path,prop,'already present, not pure-add')
    if prop=='interrupt-names':
        assert n.get('interrupts') is not None and len(cells(n.get('interrupts')))==4,(path,cells(n.get('interrupts')))
    assert n.set(prop,val)=='add'
    intended.add((path,prop))
    log(f'ADD {path} {prop}={fmt(val)} ({note})')
after=snap(root)
diffs=[(p,k) for p in sorted(set(before)|set(after)) for k in sorted(set(before.get(p,{}))|set(after.get(p,{}))) if before.get(p,{}).get(k)!=after.get(p,{}).get(k)]
log(f'DT diff base v11->v12: {len(diffs)} props')
for d in diffs: log(' diff',d,fmt(after[d[0]][d[1]]))
assert set(diffs)==intended and len(diffs)==30
# pure-add: every changed prop was absent before
assert all(before[p].get(k) is None for p,k in diffs)
fdt_v12=build_fdt(root,hdr)
r2,_=parse_fdt(fdt_v12); assert snap(r2)==after
log('v12 base FDT size',len(fdt_v12),'sha256',sha(fdt_v12),'rebuild+reparse PASS')
(V12/'base-v12.dtb').write_bytes(fdt_v12)
for p,exp in [('/spmi@1c804000/pmic@4/regulators',b'mediatek,mt6363-regulator'),('/spmi@1c804000/second_pmic@5/regulators',b'mediatek,mt6368-regulator')]:
    assert exp in find(r2,p).get('compatible'); log(f' OK regulator compatible retained {p}')
run(['dtc','-I','dtb','-O','dts','-o',str(V12/'base-v12.dts'),str(V12/'base-v12.dtb')])
log(' OK dtc decompile base-v12 rc0')

# ---- ramdisk: delete 3 dangling softdep lines only ----
log('--- ramdisk softdep cleanup ---')
ram_v11=v11[ram_off:ram_off+ram_size]
(V12/'ramdisk-v11.lz4').write_bytes(ram_v11)
run(['lz4','-d','-f',str(V12/'ramdisk-v11.lz4'),str(V12/'ramdisk-v11.cpio')])
cpio=(V12/'ramdisk-v11.cpio').read_bytes()
entries,pos=[],0
while pos < len(cpio):
    assert cpio[pos:pos+6]==b'070701',(pos,cpio[pos:pos+6])
    f=[int(cpio[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
    size,namesize=f[6],f[11]
    name=cpio[pos+110:pos+110+namesize-1].decode()
    hdr_end=(pos+110+namesize+3)&~3
    entries.append([name,f,cpio[hdr_end:hdr_end+size]])
    pos=(hdr_end+size+3)&~3
    if name=='TRAILER!!!': break
log('cpio entries',len(entries),'size',len(cpio),'trailing bytes after trailer',len(cpio)-pos)
files={e[0]:e[2] for e in entries}
ko_names={os.path.basename(k)[:-3] for k in files if k.startswith('lib/modules/') and k.endswith('.ko')}
for absent in ['mt6687-core','mt6397','mediatek-drm']:
    assert absent not in ko_names,absent
    log(f' OK dangling softdep target {absent}: no such module in ramdisk')
assert 'mt6685-core' in ko_names and 'mediatek_drm_v1' in ko_names
sd_old=files['lib/modules/modules.softdep'].decode()
log('old modules.softdep:',repr(sd_old))
DROP={'softdep clkbuf pre: mt6687-core','softdep clkbuf pre: mt6397','softdep mtk_afe_external post: mediatek-drm'}
lines=sd_old.splitlines(keepends=True)
kept=[l for l in lines if l.strip() not in DROP]
dropped=[l.strip() for l in lines if l.strip() in DROP]
assert set(dropped)==DROP and len(dropped)==3,dropped
assert 'softdep clkbuf pre: mt6685-core' in ''.join(kept)
sd_new=''.join(kept)
log('dropped softdep lines:',dropped)
log('new modules.softdep:',repr(sd_new))
new_files=dict(files); new_files['lib/modules/modules.softdep']=sd_new.encode()
changed,out=[],bytearray()
for name,f,data in entries:
    nd=new_files.get(name,data)
    if nd!=data: changed.append(name)
    f2=list(f); f2[6]=len(nd)
    out+=b'070701'+b''.join(b'%08x'%x for x in f2)
    nb=name.encode()+b'\0'; out+=nb; out+=b'\0'*((-(110+len(nb)))%4)
    out+=nd; out+=b'\0'*((-len(nd))%4)
# preserve any trailing padding after TRAILER!!! verbatim
out+=cpio[pos:]
log('cpio changed entries',changed); assert changed==['lib/modules/modules.softdep'],changed
(V12/'ramdisk-v12.cpio').write_bytes(bytes(out))
log('v12 cpio size',len(out),'sha256',sha(bytes(out)),'(v11 cpio sha256',sha(cpio)+')')
run(['lz4','-9','-l','-f','-q',str(V12/'ramdisk-v12.cpio'),str(V12/'ramdisk-v12.lz4')])
ram_v12=(V12/'ramdisk-v12.lz4').read_bytes()
log('v12 ramdisk lz4-legacy size',len(ram_v12),'magic',ram_v12[:4].hex(),'sha256',sha(ram_v12))
assert ram_v12[:4]==bytes.fromhex('02214c18')
run(['lz4','-d','-f',str(V12/'ramdisk-v12.lz4'),str(V12/'ramdisk-v12-rt.cpio')])
assert (V12/'ramdisk-v12-rt.cpio').read_bytes()==bytes(out)
log('lz4 legacy roundtrip: PASS')

# ---- repack vendor_boot v12 ----
dtb_table=bytearray(v11[dtb_off:dtb_off+64])
new_dtb_size=64+len(fdt_v12)
struct.pack_into('>I',dtb_table,4,new_dtb_size)
struct.pack_into('>I',dtb_table,32,len(fdt_v12)); struct.pack_into('>I',dtb_table,36,64)
header=bytearray(v11[:page])
struct.pack_into('<I',header,24,len(ram_v12)); struct.pack_into('<I',header,2096,2128); struct.pack_into('<I',header,2100,new_dtb_size)
img=bytearray(header); img+=ram_v12; img+=b'\0'*((-len(ram_v12))%page); img+=dtb_table; img+=fdt_v12
assert len(img)<=64*1024*1024; img+=b'\0'*(64*1024*1024-len(img))
(V12/'vendor_boot-6.12-v12.img').write_bytes(bytes(img))
log('v12 vendor_boot size',len(img),'sha256',sha(bytes(img)),f'header_size=2128 dtb_size={new_dtb_size} ramdisk_size={len(ram_v12)}')
# readback
v=(V12/'vendor_boot-6.12-v12.img').read_bytes()
rs,=struct.unpack_from('<I',v,24); hs,ds=struct.unpack_from('<II',v,2096)
doff=page+((rs+page-1)//page)*page; es,eo=struct.unpack_from('>II',v,doff+32)
log(f'readback ramdisk_size={rs} header_size={hs} dtb_size={ds} entry size={es} offset={eo} fdt_magic={v[doff+eo:doff+eo+4].hex()}')
assert hs==2128 and eo==64 and ds==64+es and v[doff+eo:doff+eo+4]==bytes.fromhex('d00dfeed')
assert v[page:page+rs]==ram_v12
rv,_=parse_fdt(v[doff+eo:doff+eo+es]); assert snap(rv)==after
for path,prop,val,note in ADD:
    assert find(rv,path).get(prop)==val,(path,prop)
log(' OK readback all 30 P1 props exact')
# fdtoverlay merged + merged diff audit
run(['fdtoverlay','-i',str(V12/'base-v12.dtb'),'-o',str(V12/'merged-v12.dtb'),str(B/'stock/rembrandt-stock.dtb')])
rm,_=parse_fdt((V12/'merged-v12.dtb').read_bytes())
log('merged nodes',sum(1 for _ in walk(rm)),'sha256',sha((V12/'merged-v12.dtb').read_bytes()))
assert sum(1 for _ in walk(rm))==1687
for p,exp in [('/spmi@1c804000/pmic@4/regulators',b'mediatek,mt6363-regulator'),('/spmi@1c804000/second_pmic@5/regulators',b'mediatek,mt6368-regulator')]:
    assert exp in find(rm,p).get('compatible')
log(' OK merged regulator compatible retained; dsi_te status',find(rm,'/soc/dsi_te').get('status'))
assert find(rm,'/soc/dsi_te').get('status')==b'okay\0'
for path,prop,val,note in ADD:
    assert find(rm,path).get(prop)==val,('merged',path,prop)
log(' OK merged (base+stock dtbo) all 30 P1 props exact, overlay did not override')
ph_m={}
for n in walk(rm):
    vv=n.get('phandle')
    if vv: ph_m[cells(vv)[0]]=n
for p,(path,rname) in sorted(EXPECT_PH.items()):
    assert ph_m[p].path()==path and ph_m[p].get('regulator-name')==(rname+'\0').encode()
log(' OK merged phandle targets unchanged for 99/101/112/121/226/254/269/399')
after_merged=snap(rm)
mdiffs=[(p,k) for p in sorted(set(before_merged)|set(after_merged)) for k in sorted(set(before_merged.get(p,{}))|set(after_merged.get(p,{}))) if before_merged.get(p,{}).get(k)!=after_merged.get(p,{}).get(k)]
log(f'DT diff merged v11->v12: {len(mdiffs)} props, equals intended set: {set(mdiffs)==intended}')
assert set(mdiffs)==intended and len(mdiffs)==30

# ---- package update ----
assert 'vendor_boot-6.12-v12' not in (PKG/'flash-mac.sh').read_text()
assert '## 2027-01-01 v12' not in (PKG/'README-首刷.md').read_text()
shutil.copy2(V12/'vendor_boot-6.12-v12.img',PKG/'vendor_boot-6.12-v12.img')
(PKG/'vendor_boot-6.12-v11.img').unlink()
flash=PKG/'flash-mac.sh'; ft=flash.read_text(); assert 'vendor_boot-6.12-v11.img' in ft and 'v11+bootv2' in ft
ft=ft.replace('vendor_boot-6.12-v11.img','vendor_boot-6.12-v12.img').replace('v11+bootv2','v12+bootv2')
assert 'v11' not in ft
flash.write_text(ft); log('flash-mac.sh synced v12:',[l for l in ft.splitlines() if 'v12' in l])
vb_sha=sha((PKG/'vendor_boot-6.12-v12.img').read_bytes())
vd_sha=sha((PKG/'vendor_dlkm.img').read_bytes()); od_sha=sha((PKG/'odm_dlkm.img').read_bytes()); boot_sha=sha((PKG/'boot-6.12-bakasu-v2.img').read_bytes())
section=f"""
## 2027-01-01 v12（P1 regulator 双胞胎/interrupt-names 纯加 + 删悬空 softdep，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v12.img（sha256 {vb_sha}），v11 已删勿刷。boot bakasu-v2、两 dlkm 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v12。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size={new_dtb_size}、ramdisk lz4 legacy、64MiB 填充。
- base DTB 纯加 30 属性（diff 审计 base 与 merged 均恰 30 项=预期集，旧名全保留）：mddriver 补 md-vmodem-supply=<99>/md-vdigrf-supply=<101>（连字符版，抄下划线原值）+ dvfsrc-vcore-supply=<112>（ccci mandatory）；dispsys_config/mmlsys_config/jpgenc×2/vdec_gcon/venc_gcon×2 补 mmdvfs-dvfsrc-vcore-supply=<112>；mdp@1f000000 补 isp-dvfsrc-vcore-supply=<112>；camisp 补 dvfsrc-vmm-supply=<226>、seninf_top 补 dvfs-vmm-supply=<226>（互补对方要的名字）；mt6368codec 补 reg_vaud18-supply=<399>、mt6363-auxadc 补 isink_load-supply=<121>、mmc/ufshci 补 dvfsrc-vcore-supply=<112>；usb0/1 补 vbus-supply=<269>、xhci0/1 补 vbus-supply=<269>+vusb33-supply=<254>（bulk mandatory）、extcon_usb1 补 vbus-supply=<269>；interrupt-names 补 gce@1e980000/1e990000=["mtk_cmdq"]、usb0/1=["device"]、xhci0/1=["host"]（interrupts 值不变）。
- phandle 核对：99/101/112/121/226/254/269/399 在 base 与 merged（base+stock dtbo）同指同一 regulator 节点（VBUCK6/VBUCK1/dvfsrc-vcore/ISINK_LOAD/vmm-proxy/VUSB/mt6375 chg-otg/VAUD18），overlay 合并后 30 属性全在、未被覆盖，regulator compatible 保留，merged 1687 节点。
- ramdisk 只删 modules.softdep 3 条悬空行（clkbuf pre mt6687-core、clkbuf pre mt6397、mtk_afe_external post mediatek-drm，三模块 ramdisk 内均不存在；clkbuf pre mt6685-core 保留），cpio 其余条目逐字节不变、lz4 legacy 回读 roundtrip。vendor_dlkm 内同名 3 条未动（二阶段 softdep 悬空只留 log 噪声，本轮只重打 ramdisk）。
- 未动（P2/无据不编）：spmi 时钟名映射与 7 个中断名、disp_pwm clocks（main 值不明）、mml_aal interrupts（SPI 不明）、scp dvfsrc-vscp（无 regulator 节点）、irtx_pwm pwm-supply-supply（置信中）、mali interrupt-names 大小写；pinctrl 角度（v12-b）无必改、加载顺序角度（v12-c）无必改，modules.load 顺序不变。
- 验证：vendor_boot 回读 header/DTB 表/30 属性全对，fdtoverlay 合并 stock dtbo PASS，dtc 反编译 rc0。log：logs/preflight-v12.log（分项 preflight-v12-a/b/c.log，打包 preflight-v12-pack.log）。
"""
with open(PKG/'README-首刷.md','a') as fh: fh.write(section)
log('README appended v12 section')
sums=''.join(f'{sha((PKG/fn).read_bytes())}  {fn}\n' for fn in ('boot-6.12-bakasu-v2.img','vendor_boot-6.12-v12.img','vendor_dlkm.img','odm_dlkm.img'))
(PKG/'SHA256SUMS').write_text(sums); log('SHA256SUMS:\n'+sums)
if ZIP.exists(): ZIP.unlink()
with zipfile.ZipFile(ZIP,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(PKG.iterdir()): z.write(p,f'rembrandt-612-first-flash/{p.name}')
log('zip repacked',ZIP,'size',ZIP.stat().st_size,'sha256',sha(ZIP.read_bytes()))
with zipfile.ZipFile(ZIP) as z:
    for i in z.infolist(): log(' zip entry',i.filename,i.file_size)
    assert not any('v11' in n for n in z.namelist())
    assert 'rembrandt-612-first-flash/vendor_boot-6.12-v12.img' in z.namelist()
    assert sha(z.read('rembrandt-612-first-flash/vendor_boot-6.12-v12.img'))==vb_sha
log('package contents:',sorted(p.name for p in PKG.iterdir()))
log('ALL CHECKS PASS (no flashing performed)')
log(f'RESULT vendor_boot-6.12-v12.img sha256={vb_sha}')
log(f'RESULT vendor_dlkm.img sha256={vd_sha} (unchanged)')
log(f'RESULT odm_dlkm.img sha256={od_sha} (unchanged)')
log(f'RESULT boot-6.12-bakasu-v2.img sha256={boot_sha} (unchanged)')
log(f'RESULT zip sha256={sha(ZIP.read_bytes())} size={ZIP.stat().st_size}')
(B/'logs/preflight-v12-pack.log').write_text('\n'.join(LOG)+'\n')
agg=['v12 preflight 2027-01-01',
'A irq/clk/reset/regulator 深挖: clocks/resets 解析全对; 真不一致为名字缺失/下划线 vs 连字符, P1 纯加双胞胎清单定案; spmi时钟/disp_pwm main/mml_aal SPI/scp dvfsrc-vscp 值不明列 P2 不编. 详 preflight-v12-a.log',
'B pinctrl: 无必改. 详 preflight-v12-b.log',
'C 顺序/deferred: 无必改, modules.load 不动; 可选删 3 条悬空 softdep 本轮 ramdisk 已删 (vendor_dlkm 副本未动). 详 preflight-v12-c.log',
f'pack v12: base DTB 纯加 30 属性 (mddriver/mmdvfs7/mdp/camisp+seninf/codec+auxadc/mmc+ufs/usb+xhci+extcon supply 双胞胎 + gce/usb/xhci interrupt-names), phandle 99/101/112/121/226/254/269/399 base/merged 一致, diff 审计 base+merged 恰 30=预期集, fdtoverlay stock dtbo PASS merged 1687 节点 regulator compatible 保留, ramdisk cpio 仅 modules.softdep 变 (删 clkbuf pre mt6687-core/mt6397, mtk_afe_external post mediatek-drm), header_size=2128 DTB entry offset=64.',
f'pack v12: vendor_boot-6.12-v12.img sha256 {vb_sha}; vendor_dlkm {vd_sha}; odm_dlkm {od_sha}; boot {boot_sha}; zip {sha(ZIP.read_bytes())} size {ZIP.stat().st_size}. 详 preflight-v12-pack.log',
'未刷机. 待实机刷 v12 抓 pstore.']
(B/'logs/preflight-v12.log').write_text('\n'.join(agg)+'\n')
print('\n'.join(agg))
