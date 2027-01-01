#!/usr/bin/env python3
import sys,struct,hashlib,subprocess,pathlib,zipfile
sys.path.insert(0,'/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *
B=pathlib.Path('/home/hatch/workspace/rembrandt-linux73'); W=B/'work-pack'; V14=W/'v14-pack'
PKG=pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP=pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
LOG=[]
def log(*a):
 s=' '.join(str(x) for x in a); print(s,flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(cmd):
 r=subprocess.run(cmd,capture_output=True,text=True); log('RUN',' '.join(cmd),'rc',r.returncode,(r.stderr or '').strip()[-200:]); assert r.returncode==0; return r
log('=== v14: mt6375 chg interrupts hex-rewrite fix ===')
v13=(PKG/'vendor_boot-6.12-v13.img').read_bytes(); log('v13 sha256',sha(v13))
page=4096; ram_size,=struct.unpack_from('<I',v13,24); hs,ds=struct.unpack_from('<II',v13,2096)
assert hs==2128
dtb_off=page+((ram_size+page-1)//page)*page
es,eo=struct.unpack_from('>II',v13,dtb_off+32); assert eo==64
fdt=v13[dtb_off+64:dtb_off+64+es]
root,hdr=parse_fdt(fdt)
def snap(r): return {n.path():dict(n.props) for n in walk(r)}
before=snap(root)
# scan same-class vs stock
stock,_=parse_fdt((B/'stock/rembrandt-base-0.dtb').read_bytes()); S=snap(stock)
hits=[]
for p in S:
 if p not in before: continue
 for k,sv in S[p].items():
  vv=before[p].get(k)
  if vv is None or vv==sv or len(sv)%4 or len(vv)%4: continue
  for i,(a,b) in enumerate(zip(cells(sv),cells(vv))):
   if a!=b:
    try:
     if int(str(a),16)==b: hits.append((p,k,i,hex(a),hex(b)))
    except: pass
log('same-class scan hits',hits)
assert {h[0] for h in hits}=={'/soc/i2c@11280000/mt6375@34/chg'} and len(hits)==7
chg=find(root,'/soc/i2c@11280000/mt6375@34/chg')
log('before interrupts',[hex(x) for x in cells(chg.get('interrupts'))])
new=[0x00,0x01,0x08,0x0b,0x17,0x1f,0x12,0x13,0x1b,0x2b,0x70]
chg.set('interrupts',pack_cells(new))
log('after interrupts',[hex(x) for x in new],'names',chg.get('interrupt-names'))
after=snap(root)
diffs=[(p,k) for p in before for k in set(before[p])|set(after[p]) if before[p].get(k)!=after[p].get(k)]
log('DT diff',diffs); assert diffs==[('/soc/i2c@11280000/mt6375@34/chg','interrupts')]
fdt14=build_fdt(root,hdr); r2,_=parse_fdt(fdt14); assert snap(r2)==after
(V14/'base-v14.dtb').write_bytes(fdt14)
run(['dtc','-I','dtb','-O','dts','-o',str(V14/'base-v14.dts'),str(V14/'base-v14.dtb')])
run(['fdtoverlay','-i',str(V14/'base-v14.dtb'),'-o',str(V14/'merged-v14.dtb'),str(B/'stock/rembrandt-stock.dtb')])
rm,_=parse_fdt((V14/'merged-v14.dtb').read_bytes())
assert cells(find(rm,'/soc/i2c@11280000/mt6375@34/chg').get('interrupts'))==new
assert b'mediatek,mt6363-regulator' in find(rm,'/spmi@1c804000/pmic@4/regulators').get('compatible')
log('merged OK chg interrupts + regulator compatible retained')
# repack, ramdisk byte-identical
ram=v13[page:page+ram_size]
table=bytearray(v13[dtb_off:dtb_off+64]); nds=64+len(fdt14)
struct.pack_into('>I',table,4,nds); struct.pack_into('>I',table,32,len(fdt14)); struct.pack_into('>I',table,36,64)
header=bytearray(v13[:page]); struct.pack_into('<I',header,2096,2128); struct.pack_into('<I',header,2100,nds)
img=bytearray(header); img+=ram; img+=b'\0'*((-len(ram))%page); img+=table; img+=fdt14
img+=b'\0'*(64*1024*1024-len(img))
(V14/'vendor_boot-6.12-v14.img').write_bytes(bytes(img))
log('v14 sha256',sha(bytes(img)),'dtb_size',nds,'ramdisk unchanged',sha(ram))
# package
(PKG/'vendor_boot-6.12-v14.img').write_bytes(bytes(img))
for old in ['vendor_boot-6.12-v13.img']:
 p=PKG/old
 if p.exists(): p.unlink(); log('removed',old)
md=PKG/'README-首刷.md'; t=md.read_text()
t=t.replace('vendor_boot-6.12-v13.img','vendor_boot-6.12-v14.img').replace('v13','v14')
t+=f"\n## v14\n- mt6375 chg interrupts 十六进制二次误写修复: <0x00 0x01 0x08 0x0b 0x17 0x1f 0x12 0x13 0x1b 0x2b 0x70>（usbid_evt=0x70）。全 DT 同类扫描仅此一处。vendor_boot-6.12-v14.img sha256 {sha(bytes(img))}。其余镜像不变，dtbo 保持 stock，勿格式化 /data。\n"
md.write_text(t)
sh=PKG/'flash-mac.sh'; s=sh.read_text().replace('vendor_boot-6.12-v13.img','vendor_boot-6.12-v14.img').replace('v13','v14'); sh.write_text(s)
names=['boot-6.12-bakasu-v2.img','vendor_boot-6.12-v14.img','vendor_dlkm.img','odm_dlkm.img']
sums='\n'.join(f"{sha((PKG/n).read_bytes())}  {n}" for n in names)+'\n'
(PKG/'SHA256SUMS').write_text(sums); log('SHA256SUMS:\n'+sums)
with zipfile.ZipFile(ZIP,'w',zipfile.ZIP_DEFLATED) as z:
 for p in sorted(PKG.iterdir()): z.write(p,f'rembrandt-612-first-flash/{p.name}')
log('zip sha256',sha(ZIP.read_bytes()),'size',ZIP.stat().st_size)
log('ALL CHECKS PASS (no flashing)')
(B/'logs/preflight-v14.log').write_text('\n'.join(LOG)+'\n')
