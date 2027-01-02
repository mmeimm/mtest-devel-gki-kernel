#!/usr/bin/env python3
"""v16: DT hyphen twins G1/G2+scmi, dlkm zero-pad + drop dup-export kos,
script F1/F2 fixes, README v16. Images/package only, NO flashing."""
import sys, struct, hashlib, subprocess, os, re, shutil, pathlib, zipfile
sys.path.insert(0, '/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *
B = pathlib.Path('/home/hatch/workspace/rembrandt-linux73'); W = B/'work-pack'; V = W/'v16-pack'; V.mkdir(parents=True, exist_ok=True)
PKG = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
EROFS = W/'erofs-pkg/usr/bin'
LOG=[]
def log(*a):
 s=' '.join(str(x) for x in a); print(s,flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(cmd):
 r=subprocess.run(cmd,capture_output=True,text=True); log('RUN',' '.join(map(str,cmd)),'rc',r.returncode)
 if r.stdout.strip(): log(' stdout:',r.stdout.strip()[-800:])
 if r.stderr.strip(): log(' stderr:',r.stderr.strip()[-800:])
 assert r.returncode==0, cmd; return r
def align(n,a): return ((n+a-1)//a)*a

def twins_list():
 t=[]
 def add(p,*names):
  for n in names: t.append((p,n,n.replace('_','-')))
 add('/bt@18000000','flavor_bin'); add('/wifi@18000000','flavor_bin')
 add('/fpsgo','fbt_cpu_mask')
 add('/lastbus','sw_version','timeout_ms','timeout_type')
 for i in range(1,9): add(f'/lastbus/monitors/monitor{i}','bus_freq_mhz','num_ports')
 add('/soc/apusys_rv','up_coredump_buf_sz'); add('/soc/cache-parity','arm_dsu_ecc_hwirq')
 add('/soc/irtx_pwm','pwm_ch','pwm_data_invert'); add('/soc/logstore','pmic_register')
 add('/soc/mdp@1f000000','dre30_hist_sram_start','thread_count')
 add('/soc/vdec_fmt@16005000','mediatek,fmt_gce_th_num','rdma0_sw_rst_done_eng','rdma0_tile_done','rdma1_sw_rst_done_eng','rdma1_tile_done','wdma0_sw_rst_done_eng','wdma0_tile_done','wdma1_sw_rst_done_eng','wdma1_tile_done')
 add('/soc/venc@17020000','port_arg_num')
 add('/speech_usip_mem','adsp_phone_call_enh_enable')
 add('/sspm@1C340000','sspm_res_ram_size','sspm_res_ram_start')
 assert len(t)==42, len(t)
 g2=['mdp_aal0','mdp_aal1','mdp_color0','mdp_color1','mdp_fg0','mdp_fg1','mdp_hdr0','mdp_hdr1','mm_mutex','mmsys_config',
 'mdp_rdma0_frame_done','mdp_rdma0_sof','mdp_rdma1_frame_done','mdp_rdma1_sof','mdp_rsz0','mdp_rsz0_frame_done','mdp_rsz1','mdp_rsz1_frame_done',
 'mdp_tdshp0','mdp_tdshp1','mdp_tdshp1_frame_done','mdp_tdshp1_sof','mdp_tdshp_frame_done','mdp_tdshp_sof','mdp_wrot0_sof','mdp_wrot0_write_frame_done','mdp_wrot1_sof','mdp_wrot1_write_frame_done']
 add('/soc/mdp@1f000000',*g2); add('/soc/mmdvfs','mediatek,support_mux')
 assert len(t)==71, len(t)
 add('/firmware/scmi/protocol@80','scmi_qos','scmi_gpupm','scmi_plt','scmi_cm','scmi_slbc','scmi_ssc','scmi_apmcupm','scmi_mminfra')
 assert len(t)==79, len(t)
 return t

def main():
 log('=== v16 pack (no flashing) ===')
 log('angles: DT compat/radix/phandle/supply/interrupt/clock; modules closure/order; pack offsets/header; AVB; logical partitions; SELinux labels/perms; userspace ABI; script order/half-flash')
 vb15=(W/'v15-pack/vendor_boot-6.12-v15.img').read_bytes(); boot=(W/'v15-pack/boot-6.12-bakasu-v3.img').read_bytes()
 vd=(W/'v15-pack/vendor_dlkm.img').read_bytes(); odm=(W/'v15-pack/odm_dlkm.img').read_bytes()
 assert sha(vb15)=='6b4de292c4e0547118c5b29fe1f108b8f06392308bb5a838aeb8a2069bb6cc73'
 assert sha(boot)=='a43d8901d81bd4f4220a2b220bcad1d40171fbac29cb4b308369d4c04b6186ca'
 assert sha(vd)=='7c4151f54bf6a24da25d23ab5f9ead83e1c55e8e67ae0a2c6317ed611325877a'
 assert sha(odm)=='9fc9bc6ab7a1aa5fa2ca7584d99af8f5f0e0a09abdbd3e02bb03c6bd37bdffe4'
 log('inputs v15 sha all match')
 page=4096; ram_size,=struct.unpack_from('<I',vb15,24); hs,ds=struct.unpack_from('<II',vb15,2096); assert hs==2128
 dtb_off=page+align(ram_size,page); es,eo=struct.unpack_from('>II',vb15,dtb_off+32); assert eo==64
 root,hdr=parse_fdt(vb15[dtb_off+64:dtb_off+64+es])
 def snap(r): return {n.path():dict(n.props) for n in walk(r)}
 before=snap(root)
 for path,old,new in twins_list():
  n=find(root,path); assert n is not None,path
  assert n.get(old) is not None,(path,old); assert n.get(new) is None,(path,new)
  assert n.set(new,n.get(old))=='add'
 after=snap(root); diff=[(p,k) for p in after for k in after[p] if before.get(p,{}).get(k)!=after[p][k]]
 assert len(diff)==79, diff
 log('DT twins added 79 (G1 42 + G2 29 + scmi optional 8), pure add raw-copy, diff=79')
 fdt16=build_fdt(root,hdr) if 'build_fdt' in globals() else None
 if fdt16 is None:
  # fdt.py API fallback: inspect names
  log('fdt globals',[x for x in globals() if 'fdt' in x.lower() or 'build' in x.lower() or 'serial' in x.lower()])
  raise SystemExit('no build_fdt')
 (V/'base-v16.dtb').write_bytes(fdt16)
 run(['fdtoverlay','-i',str(V/'base-v16.dtb'),'-o',str(V/'merged-v16.dtb'),str(B/'stock/rembrandt-stock.dtb')])
 log('fdtoverlay merged stock dtbo PASS; base-v16 size',len(fdt16),'sha',sha(fdt16))
 # vendor_boot v16: same layout, dtb table entry updated
 table=struct.pack('>IIII',0xd7b7ab1e,64+len(fdt16),64,2048)+struct.pack('>IIII',len(fdt16),64,0,0)
 # verify stock table format from v15
 oldtable=vb15[dtb_off:dtb_off+64]; log('old dt table',oldtable.hex())
 magic,total,entry_off,entry_size,entry_count,entries_size,page_size,version=struct.unpack('>IIIIIIII',oldtable[:32])
 log('dt table fields',hex(magic),total,entry_off,entry_size,entry_count,entries_size,page_size,version)
 newtable=bytearray(oldtable)
 struct.pack_into('>I',newtable,4,64+len(fdt16))
 # entry at 32: dt_size, dt_offset, id, rev (check)
 log('old entry',struct.unpack('>IIII',oldtable[32:48]))
 struct.pack_into('>I',newtable,32,len(fdt16))
 dtb_blob=bytes(newtable)+fdt16
 ramdisk=vb15[page:page+ram_size]
 header=bytearray(vb15[:2128]); struct.pack_into('<I',header,2100,len(dtb_blob))
 table_off=page+align(ram_size,page)+align(len(dtb_blob),page)
 out=bytearray(67108864); out[:2128]=header; out[page:page+ram_size]=ramdisk
 out[dtb_off:dtb_off+len(dtb_blob)]=dtb_blob
 # ramdisk table entry copied from v15 (at its table_off)
 old_table_off=page+align(ram_size,page)+align(ds,page)
 out[table_off:table_off+108]=vb15[old_table_off:old_table_off+108]
 vb16=bytes(out); (V/'vendor_boot-6.12-v16.img').write_bytes(vb16)
 log('vendor_boot v16 size',len(vb16),'sha',sha(vb16),'dtb_size',len(dtb_blob),'table_off',table_off,'ramdisk identical',out[page:page+ram_size]==ramdisk)
 # vendor_dlkm: drop 4 dup/unresolvable kos, regen meta filtering, repack, zero-pad
 rootdir=pathlib.Path('/tmp/v16-vendor_dlkm-root'); shutil.rmtree(rootdir,ignore_errors=True)
 run([str(EROFS/'fsck.erofs'),f'--extract={rootdir}',str(W/'v15-pack/vendor_dlkm.img')])
 drop=['trusted_mem.ko','rust_binder.ko','gt9886.ko','bt_drv_6858.ko']
 moddir=rootdir/'lib/modules'
 for d in drop:
  p=moddir/d; assert p.exists(),d; p.unlink(); log('dropped',d)
 for meta in ['modules.dep','modules.alias','modules.softdep','modules.load']:
  p=moddir/meta
  if not p.exists(): continue
  lines=p.read_text(errors='ignore').splitlines()
  stems=[d[:-3] for d in drop]; keep=[l for l in lines if not any(d in l or st in l.split() for d,st in zip(drop,stems))]
  p.write_text('\n'.join(keep)+'\n'); log(meta,len(lines),'->',len(keep))
 # file_contexts reuse v15
 fc=W/'v15-pack/vendor_dlkm-file_contexts'
 run([str(EROFS/'mkfs.erofs'),'-zlz4','-U','11111111-2222-3333-4444-555555555555','-L','vendor_dlkm','--all-root','-T','0',f'--file-contexts={fc}','--mount-point=/vendor_dlkm',str(V/'vendor_dlkm.img'),str(rootdir)])
 vd16=(V/'vendor_dlkm.img').read_bytes(); assert len(vd16)<=67108864
 vd16=vd16+b'\0'*(67108864-len(vd16)); (V/'vendor_dlkm.img').write_bytes(vd16)
 run([str(EROFS/'fsck.erofs'),str(V/'vendor_dlkm.img')])
 log('vendor_dlkm v16 zero-padded 67108864 sha',sha(vd16))
 odm16=odm+b'\0'*(4194304-len(odm)); (V/'odm_dlkm.img').write_bytes(odm16)
 run([str(EROFS/'fsck.erofs'),str(V/'odm_dlkm.img')])
 log('odm_dlkm v16 zero-padded 4194304 sha',sha(odm16))
 # script fixes
 script=(W/'v15-pack/flash-mac.sh').read_text()
 script=script.replace('v15 一键刷机','v16 一键刷机').replace('vendor_boot-6.12-v15.img','vendor_boot-6.12-v16.img').replace('README-首刷.md v15 总览','README-首刷.md v16 总览')
 script=script.replace('getvar() { "$FB" getvar "$1" 2>&1 | sed -n "s/^$1: //p" | tr -d \'\\r\' | head -n 1; }',
  'getvar() { "$FB" ${SERIAL:+-s "$SERIAL"} getvar "$1" 2>&1 | sed -n "s/^\\((bootloader) \\)\\{0,1\\}$1: //p" | tr -d \'\\r\' | head -n 1; }')
 # bind serial + product check after wait_fastboot yes precheck: insert helper and call in check_common
 script=script.replace('check_common() {',
 '''check_identity() {
  prod=$(getvar product); echo "product=$prod serial=${SERIAL:-?}"
  case "$prod" in *rembrandt*|*mt6895*|*22122RK93C*|*k60e*|*K60E*) ;;
    *) [ "${ALLOW_PRODUCT:-}" = "1" ] || die "product=$prod 不像 rembrandt，停（确认无误可 ALLOW_PRODUCT=1 重跑）";; esac
}
check_common() {''')
 script=script.replace('wait_fastboot yes "fastbootd"\ncheck_common\nsnap=','wait_fastboot yes "fastbootd"\ncheck_common\ncheck_identity\nsnap=')
 # part_size: no die in subshell; validate in ensure_size and dlkm checks
 script=script.replace('''part_size() { # $1=分区名，输出十进制字节数
  v=$(getvar "partition-size:$1"); [ -n "$v" ] || die "读不到 partition-size:$1"
  printf '%d' "$v" 2>/dev/null || die "partition-size:$1 值异常：$v"
}''','''part_size() { # $1=分区名，输出十进制字节数；失败输出空（调用方判空 die，子 shell die 无效）
  v=$(getvar "partition-size:$1"); case "$v" in ''|*[!0-9]*) echo "";; *) printf '%d' "$v";; esac
}''')
 script=script.replace('  cur=$(part_size "$1")\n  echo "$1 当前 $cur 字节，目标 $2"',
  '  cur=$(part_size "$1"); [ -n "$cur" ] || die "读不到 partition-size:$1（刷任何分区前停）"\n  echo "$1 当前 $cur 字节，目标 $2"')
 script=script.replace('    cur=$(part_size "$1")\n    [ "$cur" -ge "$2" ]',
  '    cur=$(part_size "$1"); [ -n "$cur" ] || die "resize 后读不到 $1 尺寸"\n    [ "$cur" -ge "$2" ]')
 script=script.replace('vd_size=$(part_size vendor_dlkm_a);','vd_size=$(part_size vendor_dlkm_a); [ -n "$vd_size" ] || die "读不到 vendor_dlkm_a 尺寸（boot 已刷，不要重启）";')
 script=script.replace('od_size=$(part_size odm_dlkm_a);','od_size=$(part_size odm_dlkm_a); [ -n "$od_size" ] || die "读不到 odm_dlkm_a 尺寸（boot 已刷，不要重启）";')
 # single device serial binding at mode detection
 script=script.replace('echo "== 预检：进 fastbootd',
 '''if [ "$mode" = "fastboot" ]; then
  SERIAL=$("$FB" devices | awk 'NF{print $1}'); n=$(printf '%s\\n' "$SERIAL" | grep -c .)
  [ "$n" = "1" ] || die "fastboot 设备数=$n，不是 1 台，停"
  export SERIAL; echo "绑定 serial=$SERIAL"
fi
echo "== 预检：进 fastbootd''')
 # all fb flash/reboot bind serial via FB wrapper: redefine FB after binding is messy; use sed on flash/reboot calls
 script=script.replace('"$FB" flash','"$FB" ${SERIAL:+-s "$SERIAL"} flash').replace('"$FB" reboot','"$FB" ${SERIAL:+-s "$SERIAL"} reboot').replace('"$FB" resize-logical-partition','"$FB" ${SERIAL:+-s "$SERIAL"} resize-logical-partition')
 (V/'flash-mac.sh').write_text(script); os.chmod(V/'flash-mac.sh',0o755)
 run(['bash','-n',str(V/'flash-mac.sh')]); log('flash-mac.sh v16 bash -n PASS lines',len(script.splitlines()))
 # README
 readme=(W/'v15-pack/README-首刷.md').read_text()
 head=f"""# rembrandt 6.12 首刷包 v16（2027-01-02，只打包未刷）

## v16 总览（当前唯一刷法，历史节在文末勿照执行）

刷 4 件（a 槽）：boot-6.12-bakasu-v3.img（67108864，{sha(boot)}）、
vendor_boot-6.12-v16.img（67108864，{sha(vb16)}）、
vendor_dlkm.img（67108864 零填充，{sha(vd16)}）、odm_dlkm.img（4194304 零填充，{sha(odm16)}）。
不刷 dtbo/vbmeta/system/product/vendor。勿格式化 /data。vbmeta_a flags 须为 3，禁止恢复原厂 vbmeta/上锁。
刷序：fastbootd 预检+resize -> bootloader 刷 boot/vendor_boot -> fastbootd 刷两 dlkm -> reboot。
脚本查 product/serial/current-slot/unlocked/snapshot/partition-size，失败即停不 reboot。
v16 修：DT 连字符双胞胎 79（mdp/mmdvfs/vdec_fmt/venc/bt/wifi/fpsgo/lastbus 等，值 raw 抄）；
vendor_dlkm 删 trusted_mem/rust_binder/gt9886/bt_drv_6858 四件必失败模块；两 dlkm 零填充至逻辑分区大小；
脚本修 part_size 子 shell die 掩盖半刷、加设备身份检查。
首启验收：桌面/触控/Wi-Fi/慢充/亮度/声音/基带/重启；查 getenforce、/proc/bootconfig、
dmesg grep ged_dispatch|region_num|unknown symbol|duplicate、battery 电量、Mali r54 模块时机、avc。
卡一屏等看门狗自动重启抓 pstore，勿长按电源。已知缺失：快充/DC调光/camera传感器/指纹/功放。

"""
 # strip old v15 overview up to history marker if present
 idx=readme.find('# 历史记录')
 if idx<0: idx=readme.find('### v14')
 body=readme[idx:] if idx>=0 else readme
 (V/'README-首刷.md').write_text(head+'\n'+body)
 log('README v16 overview written, history retained from',idx)
 # package
 for f in PKG.iterdir(): f.unlink()
 shutil.copy2(V/'vendor_boot-6.12-v16.img',PKG/'vendor_boot-6.12-v16.img')
 (PKG/'boot-6.12-bakasu-v3.img').write_bytes(boot)
 (PKG/'vendor_dlkm.img').write_bytes(vd16); (PKG/'odm_dlkm.img').write_bytes(odm16)
 shutil.copy2(V/'flash-mac.sh',PKG/'flash-mac.sh'); shutil.copy2(V/'README-首刷.md',PKG/'README-首刷.md')
 sums=f"{sha(boot)}  boot-6.12-bakasu-v3.img\n{sha(vb16)}  vendor_boot-6.12-v16.img\n{sha(vd16)}  vendor_dlkm.img\n{sha(odm16)}  odm_dlkm.img\n"
 (PKG/'SHA256SUMS').write_text(sums)
 run(['bash','-c',f'cd {PKG} && sha256sum -c SHA256SUMS'])
 with zipfile.ZipFile(ZIP,'w',zipfile.ZIP_DEFLATED) as z:
  for f in sorted(PKG.iterdir()): z.write(f,f.name)
 log('zip',ZIP.stat().st_size,sha(ZIP.read_bytes()))
 log('ALL CHECKS PASS (no flashing)')
 (B/'logs/preflight-v16.log').write_text('\n'.join(LOG)+'\n')
if __name__=='__main__': main()
