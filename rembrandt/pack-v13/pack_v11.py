#!/usr/bin/env python3
"""rembrandt 6.12 v11 pack: 2 audio compat hyphen fixes only. No flashing."""
import sys, struct, hashlib, subprocess, pathlib, zipfile, shutil
sys.path.insert(0, '/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *
B = pathlib.Path('/home/hatch/workspace/rembrandt-linux73')
W = B/'work-pack'; V11 = W/'v11-pack'
PKG = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
LOG=[]
def log(*a):
    s=' '.join(str(x) for x in a); print(s,flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()

log('=== rembrandt v11 pack (only image/package, no flashing) ===')
log('evidence: logs/preflight-v11-a.log (compat定案) + v11-b (disabled/reserved) + v11-c (prop/firmware)')
v10=(PKG/'vendor_boot-6.12-v10.img').read_bytes()
log('v10 size',len(v10),'sha256',sha(v10)); assert v10[:8]==b'VNDRBOOT'
ver,page=struct.unpack_from('<II',v10,8)
ram_size,=struct.unpack_from('<I',v10,24)
header_size,dtb_size=struct.unpack_from('<II',v10,2096)
log(f'v10 header ver={ver} page={page} ramdisk_size={ram_size} header_size={header_size} dtb_size={dtb_size}')
assert (ver,page,header_size)==(4,4096,2128)
ram_off=page; dtb_off=page+((ram_size+page-1)//page)*page
entry_size,entry_off=struct.unpack_from('>II',v10,dtb_off+32)
log(f'dtb_off={dtb_off} entry size={entry_size} offset={entry_off}'); assert entry_off==64
fdt_v10=v10[dtb_off+64:dtb_off+64+entry_size]
root,hdr=parse_fdt(fdt_v10)
def snap(r): return {n.path():dict(n.props) for n in walk(r)}
before=snap(root); intended=set()
def compat_replace(path,old,new):
    n=find(root,path); assert n is not None,path
    strs=n.get('compatible').rstrip(b'\0').decode().split('\0')
    assert old in strs,(path,strs)
    strs=[new if s==old else s for s in strs]
    n.set('compatible',('\0'.join(strs)+'\0').encode()); intended.add((path,'compatible'))
    log(f'COMPAT {path}: {old} -> {new} (now {strs})')
compat_replace('/snd_scp_ultra','mediatek,snd_scp_ultra','mediatek,snd-scp-ultra')
compat_replace('/snd_audio_dsp','mediatek,snd_audio_dsp','mediatek,snd-audio-dsp')
# 定案不动项断言
assert find(root,'/soc/dsi_te').get('compatible')==b'mediatek, dsi_te-eint\0'
assert find(root,'/soc/slbc@00113c00').get('status')==b'enable\0'
log('KEEP /soc/dsi_te compatible mediatek, dsi_te-eint (space required, strcasecmp)')
log('KEEP /soc/slbc@00113c00 status=enable (driver strcmp, okay would disable)')
after=snap(root)
diffs=[(p,k) for p in sorted(set(before)|set(after)) for k in sorted(set(before.get(p,{}))|set(after.get(p,{}))) if before.get(p,{}).get(k)!=after.get(p,{}).get(k)]
log(f'DT diff v10->v11: {len(diffs)} props {diffs}')
assert set(diffs)==intended and len(diffs)==2
fdt_v11=build_fdt(root,hdr)
r2,_=parse_fdt(fdt_v11); assert snap(r2)==after
log('v11 base FDT size',len(fdt_v11),'sha256',sha(fdt_v11),'rebuild+reparse PASS')
(V11/'base-v11.dtb').write_bytes(fdt_v11)
for p,exp in [('/spmi@1c804000/pmic@4/regulators',b'mediatek,mt6363-regulator'),('/spmi@1c804000/second_pmic@5/regulators',b'mediatek,mt6368-regulator')]:
    assert exp in find(r2,p).get('compatible'); log(f' OK regulator compatible retained {p}')
# repack: ramdisk bytes unchanged
ram=v10[ram_off:ram_off+ram_size]
dtb_table=bytearray(v10[dtb_off:dtb_off+64])
new_dtb_size=64+len(fdt_v11)
struct.pack_into('>I',dtb_table,4,new_dtb_size)
struct.pack_into('>I',dtb_table,32,len(fdt_v11)); struct.pack_into('>I',dtb_table,36,64)
header=bytearray(v10[:page])
struct.pack_into('<I',header,24,len(ram)); struct.pack_into('<I',header,2096,2128); struct.pack_into('<I',header,2100,new_dtb_size)
img=bytearray(header); img+=ram; img+=b'\0'*((-len(ram))%page); img+=dtb_table; img+=fdt_v11
assert len(img)<=64*1024*1024; img+=b'\0'*(64*1024*1024-len(img))
(V11/'vendor_boot-6.12-v11.img').write_bytes(bytes(img))
log('v11 vendor_boot size',len(img),'sha256',sha(bytes(img)),f'header_size=2128 dtb_size={new_dtb_size} ramdisk_size={len(ram)} (ramdisk bytes == v10)')
# readback
v=(V11/'vendor_boot-6.12-v11.img').read_bytes()
rs,=struct.unpack_from('<I',v,24); hs,ds=struct.unpack_from('<II',v,2096)
doff=page+((rs+page-1)//page)*page; es,eo=struct.unpack_from('>II',v,doff+32)
log(f'readback ramdisk_size={rs} header_size={hs} dtb_size={ds} entry size={es} offset={eo} fdt_magic={v[doff+eo:doff+eo+4].hex()}')
assert hs==2128 and eo==64 and v[doff+eo:doff+eo+4]==bytes.fromhex('d00dfeed')
assert v[page:page+rs]==ram
rv,_=parse_fdt(v[doff+eo:doff+eo+es]); assert snap(rv)==after
for p,new in [('/snd_scp_ultra','mediatek,snd-scp-ultra'),('/snd_audio_dsp','mediatek,snd-audio-dsp')]:
    strs=find(rv,p).get('compatible').rstrip(b'\0').decode().split('\0'); assert strs==[new]; log(f' OK readback {p} compatible={strs}')
# fdtoverlay merged
r=subprocess.run(['fdtoverlay','-i',str(V11/'base-v11.dtb'),'-o',str(V11/'merged-v11.dtb'),str(B/'stock/rembrandt-stock.dtb')],capture_output=True,text=True)
log('fdtoverlay rc',r.returncode,r.stderr.strip()[-500:]); assert r.returncode==0
rm,_=parse_fdt((V11/'merged-v11.dtb').read_bytes())
log('merged nodes',sum(1 for _ in walk(rm)))
for p,exp in [('/spmi@1c804000/pmic@4/regulators',b'mediatek,mt6363-regulator'),('/spmi@1c804000/second_pmic@5/regulators',b'mediatek,mt6368-regulator')]:
    assert exp in find(rm,p).get('compatible')
log(' OK merged regulator compatible retained; dsi_te status',find(rm,'/soc/dsi_te').get('status'))
assert find(rm,'/soc/dsi_te').get('status')==b'okay\0'
# package update
shutil.copy2(V11/'vendor_boot-6.12-v11.img',PKG/'vendor_boot-6.12-v11.img')
(PKG/'vendor_boot-6.12-v10.img').unlink()
flash=PKG/'flash-mac.sh'; ft=flash.read_text(); assert 'vendor_boot-6.12-v10.img' in ft
ft=ft.replace('vendor_boot-6.12-v10.img','vendor_boot-6.12-v11.img').replace('v10+bootv2','v11+bootv2')
flash.write_text(ft); log('flash-mac.sh synced v11:',[l for l in ft.splitlines() if 'v11' in l])
vb_sha=sha((PKG/'vendor_boot-6.12-v11.img').read_bytes())
vd_sha=sha((PKG/'vendor_dlkm.img').read_bytes()); od_sha=sha((PKG/'odm_dlkm.img').read_bytes()); boot_sha=sha((PKG/'boot-6.12-bakasu-v2.img').read_bytes())
section=f"""
## 2027-01-01 v11（音频 compatible 定案 + disabled/reserved/prop/firmware 全核，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v11.img（sha256 {vb_sha}），v10 已删勿刷。boot bakasu-v2、两 dlkm 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v11。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size={new_dtb_size}、ramdisk 与 v10 逐字节相同、64MiB 填充。
- base DTB 只改 2 属性（diff 审计恰 2 项）：/snd_scp_ultra compatible mediatek,snd_scp_ultra 改 mediatek,snd-scp-ultra（snd-soc-mtk-scp-ultra.ko alias，vendor_dlkm load 第40行）；/snd_audio_dsp mediatek,snd_audio_dsp 改 mediatek,snd-audio-dsp（snd-soc-audiodsp-common.ko alias，load 第35行）。不改则 ko 加载但 probe 永不发生。
- 定案不动：/soc/dsi_te compatible `mediatek, dsi_te-eint` 空格必须保留（驱动查 mediatek, DSI_TE-eint，of_compat_cmp=strcasecmp，空格参与比较；merged 后 status=okay）；/soc/slbc@00113c00 status=enable 保持（驱动 strcmp enable，改 okay 反而关功能）。
- disabled 全核：merged 真 disabled 仅 2 个且 stock 本来如此（mmc@11242000 host-index=2 无卡槽、usb-phy fpga-u3phy 无驱动真 PHY 是 xsphy），疑似应 enable=0，无 v11 回归。
- reserved-memory：文件内仅 3 动态节点与 stock 逐字相同，scp/sspm/mcupm/adsp/connsys/mali-csffw/ccci/apu 的 reserved 节点 stock 文件同样缺、靠 LK 运行时补 DT，不凭文件证据新造节点/地址。实机查 /proc/device-tree/reserved-memory、/proc/iomem、dmesg grep -E "cannot lookup reserved|no memory-region|no node for reserved"。
- prop/init：v10 ramdisk 非 ko 条目 935 项与 stock 逐字节相同，prop.default/fstab/rc/sepolicy/init 全 stock 原样，版本叙事 Android12/SDK31/V816 与 dlkm build.prop 一致，无 v10 引入不一致；现机用户态真实版本本地无法核对。
- firmware= 清单：全集仅 3 ko/10 条（cfg80211 regulatory.db(.p7s)、r8152 rtl_nic/*.fw 7 条、xhci-pci-renesas renesas_usb_fw.mem），均不在 ramdisk/dlkm，预期 /vendor/firmware，缺失只影响 USB 网卡/不存在的 PCI xHCI，不挡开机；硬编码固件（wlan/scp/vcp/ccci/fts/mali）预期在现机 vendor/odm 原地，首启 dmesg grep firmware 实测。
- 验证：vendor_boot 回读 header/DTB 表/2 compatible/ramdisk 字节全对，fdtoverlay 合并 stock dtbo PASS，regulator compatible 保留。log：logs/preflight-v11.log（分项 preflight-v11-a/b/c.log）。
"""
with open(PKG/'README-首刷.md','a') as fh: fh.write(section)
log('README appended v11 section')
sums=''.join(f'{sha((PKG/fn).read_bytes())}  {fn}\n' for fn in ('boot-6.12-bakasu-v2.img','vendor_boot-6.12-v11.img','vendor_dlkm.img','odm_dlkm.img'))
(PKG/'SHA256SUMS').write_text(sums); log('SHA256SUMS:\n'+sums)
if ZIP.exists(): ZIP.unlink()
with zipfile.ZipFile(ZIP,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(PKG.iterdir()): z.write(p,f'rembrandt-612-first-flash/{p.name}')
log('zip repacked',ZIP,'size',ZIP.stat().st_size,'sha256',sha(ZIP.read_bytes()))
with zipfile.ZipFile(ZIP) as z:
    for i in z.infolist(): log(' zip entry',i.filename,i.file_size)
    assert not any('v10' in n for n in z.namelist())
    assert 'rembrandt-612-first-flash/vendor_boot-6.12-v11.img' in z.namelist()
log('package contents:',sorted(p.name for p in PKG.iterdir()))
log('ALL CHECKS PASS (no flashing performed)')
log(f'RESULT vendor_boot-6.12-v11.img sha256={vb_sha}')
log(f'RESULT vendor_dlkm.img sha256={vd_sha} (unchanged)')
log(f'RESULT odm_dlkm.img sha256={od_sha} (unchanged)')
log(f'RESULT boot-6.12-bakasu-v2.img sha256={boot_sha} (unchanged)')
log(f'RESULT zip sha256={sha(ZIP.read_bytes())} size={ZIP.stat().st_size}')
(B/'logs/preflight-v11-pack.log').write_text('\n'.join(LOG)+'\n')
# aggregate log
agg=['v11 preflight 2027-01-01',
'A 未定案定案: snd_scp_ultra/snd_audio_dsp compatible 下划线改连字符已修; dsi_te 空格保留; slbc status=enable 保留. 详 preflight-v11-a.log',
'B disabled/reserved: 真disabled仅2 stock本来如此 疑似应enable=0; reserved-memory 3动态节点与stock相同, 缺节点靠LK运行时补, 不新造. 详 preflight-v11-b.log',
'C prop/firmware: ramdisk非ko 935项与stock逐字节相同无不一致; firmware=仅3ko/10条预期/vendor/firmware不挡开机. 详 preflight-v11-c.log',
f'pack v11: vendor_boot-6.12-v11.img sha256 {vb_sha}; vendor_dlkm {vd_sha}; odm_dlkm {od_sha}; zip {sha(ZIP.read_bytes())}. 详 preflight-v11-pack.log',
'未刷机. 待实机刷 v11 抓 pstore.']
(B/'logs/preflight-v11.log').write_text('\n'.join(agg)+'\n')
print('\n'.join(agg))
