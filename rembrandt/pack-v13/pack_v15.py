#!/usr/bin/env python3
"""rembrandt 6.12 v15 pack: DT compat/hyphen twins + vendor ramdisk table entry
+ boot zero-pad to partition size + vendor_dlkm load/softdep cleanup
+ flash-mac.sh prechecks + README v15 overview. Images/package only, NO flashing.

Evidence: logs/preflight-v15-dt.log (F1/F2), preflight-v15-binding.log (N1-N6),
preflight-v15-modules.log (F1-F3), preflight-v15-ramdisk.log (P1-1..P1-4).
"""
import sys, struct, hashlib, subprocess, os, re, shutil, pathlib, zipfile, tempfile
sys.path.insert(0, '/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *

B = pathlib.Path('/home/hatch/workspace/rembrandt-linux73'); W = B / 'work-pack'; V15 = W / 'v15-pack'
PKG = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
EROFS = W / 'erofs-pkg/usr/bin'
PART = 67108864
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    log('RUN', ' '.join(str(c) for c in cmd), 'rc', r.returncode)
    if r.stdout.strip(): log(' stdout:', r.stdout.strip()[-1500:])
    if r.stderr.strip(): log(' stderr:', r.stderr.strip()[-1500:])
    assert r.returncode == 0, cmd
    return r
def align(n, a): return ((n + a - 1) // a) * a
def strlist(v): return v.rstrip(b'\0').decode().split('\0') if v else []
def enc_strlist(xs): return b''.join(x.encode() + b'\0' for x in xs)

def stage_input(pkg_name, fallbacks=(), prefer_staged=False):
    """v14 inputs from package; staged copy kept so reruns after package update work.
    prefer_staged for same-name in/out files (vendor_dlkm/odm_dlkm): staged v14 input wins."""
    staged = V15 / 'input' / pkg_name
    if prefer_staged and staged.exists(): return staged.read_bytes()
    src = PKG / pkg_name
    if src.exists():
        staged.parent.mkdir(parents=True, exist_ok=True)
        if not staged.exists() or sha(staged.read_bytes()) != sha(src.read_bytes()):
            shutil.copy2(src, staged)
        return staged.read_bytes()
    if staged.exists(): return staged.read_bytes()
    for f in fallbacks:
        if f.exists(): return f.read_bytes()
    raise FileNotFoundError(pkg_name)

def main():
    log('=== rembrandt v15 pack (only image/package/repo files, no flashing) ===')
    log('evidence: preflight-v15-dt F1/F2 + binding N1-N6 + modules F1-F3 + ramdisk P1-1..P1-4')
    log('summary dt: F1 usb_boost/offload compat underscore vs hyphen alias; F2 25 hyphen twins missing')
    log('summary binding: N1 usb_boost N2 offload N3 vdec/venc generic-only N4 jpgdec0->jpgdec'
        ' N5 imgsys->imgsys-isp71 N6 thermal-ntc/tsx no driver (DT unchanged, watchlist)')
    log('summary modules: F1 trusted_mem dup-export vs tmem_ffa; F2 rust_binder 2 unresolved;'
        ' F3 vendor softdep 4 dangling')
    log('summary ramdisk: P1-1 vendor ramdisk table all-zero; P1-2 no AVB + boot unpadded/old footer'
        ' + flags=3 unchecked; P1-3 flash-mac.sh no precheck/resize, failures masked, order vs README;'
        ' P1-4 README stale/contradictory')
    v14 = stage_input('vendor_boot-6.12-v14.img', [W / 'v14-pack/vendor_boot-6.12-v14.img'])
    boot2 = stage_input('boot-6.12-bakasu-v2.img', [B / 'out/boot-6.12-bakasu-v2.img'])
    vd_old = stage_input('vendor_dlkm.img', prefer_staged=True)
    odm = stage_input('odm_dlkm.img', prefer_staged=True)
    assert sha(v14) == '8dd607b9f23b9eecc6f38e8101080973bde9f3cd0e7961b9d5770ce47ade9bf2', sha(v14)
    assert sha(boot2) == '35f38dfa1c955fd2ebe5df73f0617ceed72f7f32b827fb099f7d185a3b4b3c14', sha(boot2)
    assert sha(vd_old) == 'dbbaab2dd97e863b81266c1e3cc5c3b5e4e5462917989dac76b380f3da6c06b1', sha(vd_old)
    assert sha(odm) == '9fc9bc6ab7a1aa5fa2ca7584d99af8f5f0e0a09abdbd3e02bb03c6bd37bdffe4', sha(odm)
    log('inputs v14 vendor_boot / boot v2 / vendor_dlkm(v10) / odm_dlkm(v10) sha256 all match SHA256SUMS')

    # ---------- 1. base DTB: compat twins (pure prepend, old name retained) ----------
    log('--- 1. base DTB compat twins + 25 hyphen twins (pure add, old names retained) ---')
    page = 4096
    ram_size, = struct.unpack_from('<I', v14, 24)
    hs, ds = struct.unpack_from('<II', v14, 2096); assert hs == 2128
    dtb_off14 = page + align(ram_size, page)
    es, eo = struct.unpack_from('>II', v14, dtb_off14 + 32); assert eo == 64
    fdt14 = v14[dtb_off14 + 64:dtb_off14 + 64 + es]
    root, hdr = parse_fdt(fdt14)
    def snap(r): return {n.path(): dict(n.props) for n in walk(r)}
    before = snap(root)
    # ko alias/match evidence (checked against shipped ko .modinfo/strings):
    #  usb_boost.ko alias=mediatek,usb-boost, match table also has mediatek,mt6895-usb-boost
    #  mtk-soc-offload-common.ko alias=mediatek,mt-soc-offload-common
    #  mtk-vcodec-dec/enc.ko alias generic mediatek,vcodec-dec/enc (no mt6895 variant)
    #  jpeg-driver.ko no alias, compat strings mediatek,jpgdec/jpgdec_c1
    #  mtk_imgsys_isp71.ko alias=mediatek,imgsys-isp71
    compat_edits = [
        ('/soc/usb_boost_manager', ['mediatek,usb_boost'],
         ['mediatek,mt6895-usb-boost', 'mediatek,usb-boost', 'mediatek,usb_boost']),
        ('/mt_soc_offload_common', ['mediatek,mt_soc_offload_common'],
         ['mediatek,mt-soc-offload-common', 'mediatek,mt_soc_offload_common']),
        ('/soc/vdec@16000000', ['mediatek,mt6895-vcodec-dec'],
         ['mediatek,vcodec-dec', 'mediatek,mt6895-vcodec-dec']),
        ('/soc/venc@17020000', ['mediatek,mt6895-vcodec-enc'],
         ['mediatek,vcodec-enc', 'mediatek,mt6895-vcodec-enc']),
        ('/soc/jpgdec0@17040000', ['mediatek,jpgdec0'],
         ['mediatek,jpgdec', 'mediatek,jpgdec0']),
        ('/soc/imgsys_fw@15000000', ['mediatek,imgsys'],
         ['mediatek,imgsys-isp71', 'mediatek,imgsys']),
    ]
    for path, old, new in compat_edits:
        n = find(root, path); assert n is not None, path
        assert strlist(n.get('compatible')) == old, (path, strlist(n.get('compatible')))
        n.set('compatible', enc_strlist(new))
        log('compat', path, old, '->', new)
    # F2: 25 hyphen twins, raw-copy underscore value (preflight-v15-dt.log F2 list)
    twins = [
        ('/spmi_pmif_mpu@1c804900', 'mediatek,pmic_all_rgn_en', 'mediatek,pmic-all-rgn-en'),
        ('/soc/emimpu@10226000', 'clear_md', 'clear-md'),
        ('/soc/gpueb@13c00000', 'mbox_count', 'mbox-count'),
        ('/soc/gpueb@13c00000', 'mbox_size', 'mbox-size'),
        ('/soc/gpueb@13c00000', 'slot_size', 'slot-size'),
        ('/soc/gpueb@13c00000', 'ts_mbox', 'ts-mbox'),
        ('/soc/gpueb@13c00000', 'send_table', 'send-table'),
        ('/soc/gpueb@13c00000', 'send_name_table', 'send-name-table'),
        ('/soc/gpueb@13c00000', 'recv_table', 'recv-table'),
        ('/soc/gpueb@13c00000', 'recv_name_table', 'recv-name-table'),
        ('/soc/gpueb@13c00000', 'gpueb_mem_table', 'gpueb-mem-table'),
        ('/soc/gpueb@13c00000', 'gpueb_mem_name_table', 'gpueb-mem-name-table'),
        ('/soc/mmlsys_config@1f800000', 'event_ir_mml_ready', 'event-ir-mml-ready'),
        ('/soc/mmlsys_config@1f800000', 'event_ir_disp_ready', 'event-ir-disp-ready'),
        ('/soc/mmlsys_config@1f800000', 'event_ir_mml_stop', 'event-ir-mml-stop'),
        ('/soc/mmlsys_config@1f800000', 'event_ir_eof', 'event-ir-eof'),
        ('/soc/mmlsys_config@1f800000', 'event_racing_pipe0', 'event-racing-pipe0'),
        ('/soc/mmlsys_config@1f800000', 'event_racing_pipe1', 'event-racing-pipe1'),
        ('/soc/mmlsys_config@1f800000', 'event_racing_pipe1_next', 'event-racing-pipe1-next'),
        ('/protected-memory-allocator', 'gpr_offset', 'gpr-offset'),
        ('/protected-memory-allocator', 'gpr_id', 'gpr-id'),
        ('/protected-memory-allocator', 'gmpu_table_size', 'gmpu-table-size'),
        ('/protected-memory-allocator', 'protected_reserve_size', 'protected-reserve-size'),
        ('/pd_adapter', 'adapter_name', 'adapter-name'),
        ('/pd_adapter', 'force_cv', 'force-cv'),
    ]
    assert len(twins) == 25
    for path, oldp, newp in twins:
        n = find(root, path); assert n is not None, path
        assert n.get(oldp) is not None, (path, oldp)
        assert n.get(newp) is None, (path, newp)
        assert n.set(newp, n.get(oldp)) == 'add'
    log('hyphen twins added 25 (spmi_pmif_mpu 1, emimpu 1, gpueb 10, mmlsys_config 7,'
        ' protected-memory-allocator 4, pd_adapter 2), values raw-copied, underscore retained')
    log('thermal-ntc1-3/tsx: DT unchanged (no io-channels evidence; binding N6), README watchlist only')
    after = snap(root)
    diffs = sorted((p, k) for p in before for k in set(before[p]) | set(after[p])
                   if before[p].get(k) != after[p].get(k))
    expected = sorted([(p, 'compatible') for p, _, _ in compat_edits] + [(p, n) for p, _, n in twins])
    log('DT diff count', len(diffs), 'expected', len(expected))
    assert diffs == expected, (set(diffs) ^ set(expected))
    assert set(after) == set(before), 'node set changed'
    fdt15 = build_fdt(root, hdr)
    r2, _ = parse_fdt(fdt15); assert snap(r2) == after
    (V15 / 'base-v15.dtb').write_bytes(fdt15)
    log('base-v15.dtb size', len(fdt15), 'sha256', sha(fdt15), '(v14 base', len(fdt14), sha(fdt14), ')')
    run(['dtc', '-I', 'dtb', '-O', 'dts', '-o', str(V15 / 'base-v15.dts'), str(V15 / 'base-v15.dtb')])
    run(['fdtoverlay', '-i', str(V15 / 'base-v15.dtb'), '-o', str(V15 / 'merged-v15.dtb'),
         str(B / 'stock/rembrandt-stock.dtb')])
    rm, _ = parse_fdt((V15 / 'merged-v15.dtb').read_bytes())
    msnap = snap(rm)
    for path, old, new in compat_edits:
        assert strlist(find(rm, path).get('compatible')) == new, path
    for path, oldp, newp in twins:
        assert find(rm, path).get(newp) == before[path][oldp], (path, newp)
    assert b'mediatek,mt6363-regulator' in find(rm, '/spmi@1c804000/pmic@4/regulators').get('compatible')
    assert b'mediatek,mt6368-regulator' in find(rm, '/spmi@1c804000/second_pmic@5/regulators').get('compatible')
    merged14, _ = parse_fdt((W / 'v14-pack/merged-v14.dtb').read_bytes())
    mbefore = snap(merged14)
    mdiffs = sorted((p, k) for p in mbefore for k in set(mbefore[p]) | set(msnap[p])
                    if mbefore[p].get(k) != msnap[p].get(k))
    assert mdiffs == expected, (set(mdiffs) ^ set(expected))
    log('fdtoverlay merged stock dtbo PASS; regulator compatible retained;'
        ' merged diff == base diff == 31 expected props; nodes', len(msnap))

    # ---------- 2. vendor_boot v15: same ramdisk, new DTB, ramdisk table entry ----------
    log('--- 2. vendor_boot v15 (ramdisk byte-identical, vendor ramdisk table entry written) ---')
    def vb_header(img):
        h = {}
        h['magic'] = img[:8]
        (h['header_version'], h['page_size'], h['kernel_addr'], h['ramdisk_addr'],
         h['ramdisk_size']) = struct.unpack_from('<5I', img, 8)
        h['cmdline'] = img[28:28 + 2048].split(b'\0')[0]
        h['tags_addr'], = struct.unpack_from('<I', img, 2076)
        h['name'] = img[2080:2096]
        h['header_size'], h['dtb_size'] = struct.unpack_from('<II', img, 2096)
        h['dtb_addr'], = struct.unpack_from('<Q', img, 2104)
        (h['table_size'], h['table_entry_num'], h['table_entry_size'],
         h['bootconfig_size']) = struct.unpack_from('<4I', img, 2112)
        return h
    h14 = vb_header(v14)
    log('v14 header', {k: (v if not isinstance(v, bytes) else v) for k, v in h14.items()})
    assert h14['magic'] == b'VNDRBOOT' and h14['header_version'] == 4 and h14['page_size'] == page
    assert (h14['table_size'], h14['table_entry_num'], h14['table_entry_size'],
            h14['bootconfig_size']) == (108, 1, 108, 0)
    ram = v14[page:page + ram_size]
    log('ramdisk size', ram_size, 'sha256', sha(ram))
    # v14 table segment was all zero (ramdisk P1-1): prove before fixing
    table_off14 = align(dtb_off14 + ds, page)
    assert v14[table_off14:table_off14 + 108] == b'\0' * 108
    log('v14 ramdisk table @', table_off14, 'all-zero confirmed (entry size/type = 0/0)')
    nds = 64 + len(fdt15)
    dt_table = bytearray(v14[dtb_off14:dtb_off14 + 64])
    struct.pack_into('>I', dt_table, 4, nds)          # dt_table total_size
    struct.pack_into('>I', dt_table, 32, len(fdt15))  # entry dt_size
    struct.pack_into('>I', dt_table, 36, 64)          # entry dt_offset
    header = bytearray(v14[:page]); struct.pack_into('<I', header, 2100, nds)
    img = bytearray(header); img += ram; img += b'\0' * ((-len(ram)) % page)
    dtb_off = len(img); assert dtb_off == dtb_off14
    img += dt_table; img += fdt15
    table_off = align(len(img), page)
    img += b'\0' * (table_off - len(img))
    entry = struct.pack('<III', ram_size, 0, 1) + b'\0' * 32 + struct.pack('<16I', *([0] * 16))
    assert len(entry) == 108
    img += entry
    bootconfig_off = align(len(img), page)
    img += b'\0' * (bootconfig_off - len(img))  # bootconfig_size=0: page stays zero
    assert len(img) <= PART
    img += b'\0' * (PART - len(img))
    vb15 = bytes(img)
    (V15 / 'vendor_boot-6.12-v15.img').write_bytes(vb15)
    # readback: every header field + table entry + segments
    h15 = vb_header(vb15)
    log('v15 header', h15)
    for k in h14:
        if k != 'dtb_size': assert h15[k] == h14[k], (k, h14[k], h15[k])
    assert h15['dtb_size'] == nds and vb15[2128:page] == b'\0' * (page - 2128)
    assert vb15[page:page + ram_size] == ram, 'ramdisk not byte-identical to v14'
    assert vb15[page + ram_size:dtb_off] == b'\0' * (dtb_off - page - ram_size)
    magic, total, hsz, esz, ecnt, eoff, pgsz, ver = struct.unpack_from('>8I', vb15, dtb_off)
    assert (magic, total, hsz, esz, ecnt, eoff, ver) == (0xd7b7ab1e, nds, 32, 32, 1, 32, 0), \
        (hex(magic), total, hsz, esz, ecnt, eoff, ver)
    dsz, doff = struct.unpack_from('>II', vb15, dtb_off + 32)
    assert (dsz, doff) == (len(fdt15), 64)
    assert vb15[dtb_off + 64:dtb_off + 64 + dsz] == fdt15
    e_size, e_off, e_type = struct.unpack_from('<III', vb15, table_off)
    e_name = vb15[table_off + 12:table_off + 44]
    e_board = struct.unpack_from('<16I', vb15, table_off + 44)
    log('ramdisk table entry @', table_off, 'size', e_size, 'offset', e_off, 'type', e_type,
        'name', e_name, 'board_id', e_board)
    assert (e_size, e_off, e_type) == (ram_size, 0, 1) and e_size == h15['ramdisk_size']
    assert e_name == b'\0' * 32 and e_board == tuple([0] * 16)
    assert vb15[table_off + 108:bootconfig_off] == b'\0' * (bootconfig_off - table_off - 108)
    assert vb15[bootconfig_off:] == b'\0' * (PART - bootconfig_off)
    log('vendor_boot-6.12-v15.img size', len(vb15), 'sha256', sha(vb15),
        'dtb_off', dtb_off, 'dtb_size', nds, 'table_off', table_off,
        'bootconfig_off', bootconfig_off, 'ramdisk byte-identical to v14 PASS')

    # ---------- 3. boot v3: zero-pad to partition size ----------
    log('--- 3. boot v3 (zero-pad to 67108864, kernel/ramdisk/cmdline unchanged) ---')
    def boot_header(img):
        h = {'magic': img[:8]}
        h['kernel_size'], h['ramdisk_size'], h['os_version'], h['header_size'] = \
            struct.unpack_from('<4I', img, 8)
        h['reserved'] = struct.unpack_from('<4I', img, 24)
        h['header_version'], = struct.unpack_from('<I', img, 40)
        h['cmdline'] = img[44:44 + 1536].split(b'\0')[0]
        h['signature_size'], = struct.unpack_from('<I', img, 1580)
        return h
    bh2 = boot_header(boot2); log('boot v2 header', bh2, 'size', len(boot2))
    assert bh2['magic'] == b'ANDROID!' and bh2['header_version'] == 4 and bh2['header_size'] == 1584
    assert len(boot2) < PART
    boot3 = boot2 + b'\0' * (PART - len(boot2))
    (V15 / 'boot-6.12-bakasu-v3.img').write_bytes(boot3)
    assert boot_header(boot3) == bh2 and boot3[:len(boot2)] == boot2
    assert boot3[len(boot2):] == b'\0' * (PART - len(boot2)) and boot3[-64:] == b'\0' * 64
    log('boot-6.12-bakasu-v3.img size', len(boot3), 'sha256', sha(boot3),
        'prefix == v2 byte-identical, tail zero (old AVB footer overwritten) PASS')

    # ---------- 4. vendor_dlkm repack: load/softdep cleanup only ----------
    log('--- 4. vendor_dlkm repack (v10 label/perm/build.prop rules, load/softdep cleanup) ---')
    vd_stage = pathlib.Path('/tmp/v15-vendor_dlkm-root')  # /tmp: no host xattrs; sequential extracts (tmpfs small)
    if vd_stage.exists(): shutil.rmtree(vd_stage)
    (V15 / 'vendor_dlkm-v14.img').write_bytes(vd_old)
    run([str(EROFS / 'fsck.erofs'), f'--extract={vd_stage}', str(V15 / 'vendor_dlkm-v14.img')])
    md = vd_stage / 'lib/modules'
    ko_old = {p.name: p.read_bytes() for p in sorted(md.glob('*.ko'))}
    load_old = (md / 'modules.load').read_text().splitlines()
    soft_old = (md / 'modules.softdep').read_text().splitlines()
    log('vendor_dlkm ko', len(ko_old), 'modules.load lines', len(load_old), 'softdep lines', len(soft_old))
    assert load_old[62] == 'tmem_ffa.ko' and load_old[67] == 'trusted_mem.ko' \
        and load_old[261] == 'rust_binder.ko', (load_old[62], load_old[67], load_old[261])
    load_new = [l for l in load_old if l not in ('trusted_mem.ko', 'rust_binder.ko')]
    assert len(load_new) == len(load_old) - 2 and 'tmem_ffa.ko' in load_new
    drop_soft = {'softdep mtk_afe_external post: mediatek-drm',
                 'softdep clkbuf pre: mt6687-core',
                 'softdep clkbuf pre: mt6397',
                 'softdep mali_kbase_mt6895_a16w pre: memory_group_manager'}
    assert drop_soft <= set(soft_old), drop_soft - set(soft_old)
    soft_new = [l for l in soft_old if l not in drop_soft]
    assert len(soft_new) == len(soft_old) - 4
    assert 'softdep clkbuf pre: mt6685-core' in soft_new
    (md / 'modules.load').write_text('\n'.join(load_new) + '\n')
    (md / 'modules.softdep').write_text('\n'.join(soft_new) + '\n')
    log('modules.load 319->317 (removed trusted_mem.ko dup-export, rust_binder.ko 2 unresolved syms);'
        ' modules.softdep removed 4 dangling:', sorted(drop_soft))
    bp_sha = sha((vd_stage / 'etc/build.prop').read_bytes())
    assert bp_sha == '3c7be61f5a36ca52358c8231489c255034fc48440dd8663c037c88a89e69b524'
    meta_old = {n: (md / n).read_bytes() for n in ('modules.alias', 'modules.dep')}
    for dirpath, dirnames, filenames in os.walk(vd_stage):
        os.chmod(dirpath, 0o755)
        for fn in filenames: os.chmod(os.path.join(dirpath, fn), 0o644)
    os.chmod(vd_stage, 0o755)
    fc = V15 / 'vendor_dlkm-file_contexts'
    fc.write_text('/vendor_dlkm(/.*)? u:object_r:vendor_file:s0\n'
                  '/vendor_dlkm/etc(/.*)? u:object_r:vendor_configs_file:s0\n')
    vd_img = V15 / 'vendor_dlkm.img'
    if vd_img.exists(): vd_img.unlink()
    run([str(EROFS / 'mkfs.erofs'), '-zlz4', '-U', '11111111-2222-3333-4444-555555555555',
         '-L', 'vendor_dlkm', '--all-root', '-T', '0', f'--file-contexts={fc}',
         '--mount-point=/vendor_dlkm', str(vd_img), str(vd_stage)])
    shutil.rmtree(vd_stage, ignore_errors=True)  # free tmpfs before verify extract
    vd_new = vd_img.read_bytes()
    log('vendor_dlkm.img new size', len(vd_new), 'sha256', sha(vd_new), '(old', len(vd_old), sha(vd_old), ')')
    run([str(EROFS / 'fsck.erofs'), str(vd_img)])
    log('fsck.erofs vendor_dlkm rc=0 PASS')
    vd_verify = pathlib.Path('/tmp/v15-verify-vendor_dlkm')
    if vd_verify.exists(): shutil.rmtree(vd_verify)
    run([str(EROFS / 'fsck.erofs'), f'--extract={vd_verify}', str(vd_img)])
    vmd = vd_verify / 'lib/modules'
    assert {p.name: p.read_bytes() for p in vmd.glob('*.ko')} == ko_old, 'ko bytes changed'
    assert (vmd / 'modules.load').read_text().splitlines() == load_new
    assert (vmd / 'modules.softdep').read_text().splitlines() == soft_new
    for n, b in meta_old.items(): assert (vmd / n).read_bytes() == b, n
    assert sha((vd_verify / 'etc/build.prop').read_bytes()) == bp_sha
    bad_perm = []
    for dirpath, dirnames, filenames in os.walk(vd_verify):
        if oct(os.stat(dirpath).st_mode & 0o777) != '0o755': bad_perm.append(dirpath)
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if oct(os.stat(p).st_mode & 0o777) != '0o644': bad_perm.append(p)
    assert not bad_perm, bad_perm[:5]
    labels = sorted(set(re.findall(rb'u:object_r:[a-z_]+:s0', vd_new)))
    assert labels == [b'u:object_r:vendor_configs_file:s0', b'u:object_r:vendor_file:s0'], labels
    assert b'hatch_tainted' not in vd_new
    def label_of(img_path, data, path):
        out = subprocess.run([str(EROFS / 'dump.erofs'), f'--path={path}', str(img_path)],
                             capture_output=True, text=True).stdout
        nid = int(re.search(r'NID:\s*(\d+)', out).group(1))
        xs = int(re.search(r'Xattr size:\s*(\d+)', out).group(1)); assert xs >= 16
        xoff = (nid << 5) + 32
        if data[xoff + 4] >= 1:
            sid, = struct.unpack_from('<I', data, xoff + 12); eoff = sid * 4
        else:
            eoff = xoff + 12
        nidx, nlen, vsz = struct.unpack_from('<BBH', data, eoff)
        nm = data[eoff + 4:eoff + 4 + nlen + 1]
        val = data[eoff + 4 + nlen + 1:eoff + 4 + nlen + 1 + vsz]
        return nm.decode(), val.rstrip(b'\0').decode()
    for path, exp in [('/', 'u:object_r:vendor_file:s0'), ('/etc', 'u:object_r:vendor_configs_file:s0'),
                      ('/etc/build.prop', 'u:object_r:vendor_configs_file:s0'),
                      ('/lib/modules', 'u:object_r:vendor_file:s0'),
                      ('/lib/modules/modules.load', 'u:object_r:vendor_file:s0'),
                      ('/lib/modules/modules.softdep', 'u:object_r:vendor_file:s0'),
                      ('/lib/modules/tmem_ffa.ko', 'u:object_r:vendor_file:s0')]:
        nm, val = label_of(vd_img, vd_new, path)
        log(' label', path, nm, val); assert val == exp
    log('vendor_dlkm verify: ko bytes identical, only load/softdep changed, perms 755/644,'
        ' build.prop stock sha, labels vendor_file/vendor_configs_file PASS')
    # odm_dlkm unchanged: fsck only
    (V15 / 'odm_dlkm.img').write_bytes(odm)
    run([str(EROFS / 'fsck.erofs'), str(V15 / 'odm_dlkm.img')])
    log('odm_dlkm.img unchanged size', len(odm), 'sha256', sha(odm), 'fsck rc=0 PASS')

    # ---------- 5. module load closure simulation (dup-export + undef modeled) ----------
    log('--- 5. load closure simulation ramdisk -> vendor_dlkm -> odm_dlkm ---')
    _elf_cache = {}
    def elf_syms(data):
        key = sha(data)
        if key in _elf_cache: return _elf_cache[key]
        assert data[:4] == b'\x7fELF' and data[4] == 2 and data[5] == 1
        shoff, = struct.unpack_from('<Q', data, 0x28)
        shentsize, shnum, shstrndx = struct.unpack_from('<HHH', data, 0x3a)
        secs = []
        for i in range(shnum):
            secs.append(struct.unpack_from('<IIQQQQIIQQ', data, shoff + i * shentsize))
        shstr = secs[shstrndx]; shstr_data = data[shstr[4]:shstr[4] + shstr[5]]
        def sname(o):
            e = shstr_data.index(b'\0', o); return shstr_data[o:e].decode()
        exports, undef, weak = set(), set(), set()
        for s in secs:
            if s[1] != 2: continue  # SHT_SYMTAB
            strtab = secs[s[6]]; strs = data[strtab[4]:strtab[4] + strtab[5]]
            for off in range(s[4], s[4] + s[5], 24):
                st_name, st_info, st_other, st_shndx = struct.unpack_from('<IBBH', data, off)
                if not st_name: continue
                e = strs.index(b'\0', st_name); name = strs[st_name:e].decode()
                if name.startswith('__ksymtab_'): exports.add(name[len('__ksymtab_'):])
                elif st_shndx == 0 and (st_info >> 4) == 1: undef.add(name)
                elif st_shndx == 0 and (st_info >> 4) == 2: weak.add(name)
        _elf_cache[key] = (exports, undef, weak)
        return _elf_cache[key]
    vmlinux = (B / 'logs/bakasu-build/vmlinux.elf').read_bytes()
    kernel_exports, _, _ = elf_syms(vmlinux)
    log('bakasu kernel exports', len(kernel_exports))
    assert len(kernel_exports) == 10429
    # ramdisk cpio from v15 vendor_boot (== v14 ramdisk)
    (V15 / 'ramdisk-v15.lz4').write_bytes(ram)
    run(['lz4', '-d', '-f', str(V15 / 'ramdisk-v15.lz4'), str(V15 / 'ramdisk-v15.cpio')])
    def parse_cpio(data):
        files, pos = {}, 0
        while pos + 110 <= len(data):
            assert data[pos:pos + 6] == b'070701', data[pos:pos + 6]
            f = [int(data[pos + 6 + i * 8:pos + 14 + i * 8], 16) for i in range(13)]
            filesize, namesize = f[6], f[11]
            name = data[pos + 110:pos + 110 + namesize - 1].decode()
            dstart = (pos + 110 + namesize + 3) & ~3
            if name == 'TRAILER!!!': break
            files[name.lstrip('./')] = data[dstart:dstart + filesize]
            pos = (dstart + filesize + 3) & ~3
        return files
    ram_files = parse_cpio((V15 / 'ramdisk-v15.cpio').read_bytes())
    def part_from_files(files, prefix='lib/modules/'):
        ko = {n[len(prefix):]: b for n, b in files.items()
              if n.startswith(prefix) and n.endswith('.ko') and '/' not in n[len(prefix):]}
        return ko, files[prefix + 'modules.load'].decode().splitlines(), \
            files[prefix + 'modules.dep'].decode(), files[prefix + 'modules.softdep'].decode()
    def part_from_dir(rootdir):
        mdir = rootdir / 'lib/modules'
        ko = {p.name: p.read_bytes() for p in mdir.glob('*.ko')}
        return ko, (mdir / 'modules.load').read_text().splitlines(), \
            (mdir / 'modules.dep').read_text(), (mdir / 'modules.softdep').read_text()
    odm_stage = pathlib.Path('/tmp/v15-odm_dlkm-root')
    if odm_stage.exists(): shutil.rmtree(odm_stage)
    run([str(EROFS / 'fsck.erofs'), f'--extract={odm_stage}', str(V15 / 'odm_dlkm.img')])
    ram_part = part_from_files(ram_files)
    odm_part = part_from_dir(odm_stage)
    vd_part_new = part_from_dir(vd_verify)
    # old vendor part: same ko/dep, old load/softdep (pre-fix modeling proof)
    vd_part_old = (vd_part_new[0], load_old, vd_part_new[2], '\n'.join(soft_old) + '\n')
    def simulate(parts):
        loaded, loading, provided, failures, weak_missing = {}, set(), {}, [], [0]
        counts = []
        for pname, (ko, load, dep_text, soft_text) in parts:
            dep = {}
            for line in dep_text.splitlines():
                if ':' in line:
                    a, b = line.split(':', 1)
                    dep[os.path.basename(a.strip())] = [os.path.basename(x) for x in b.split()]
            soft = {}
            for line in soft_text.splitlines():
                p = line.split()
                if len(p) >= 4 and p[0] == 'softdep':
                    soft.setdefault(p[1].replace('-', '_'), []).append((p[2], p[3:]))
            by_norm = {fn[:-3].replace('-', '_'): fn for fn in ko}
            start = len(loaded)
            def load_one(fn):
                norm = fn[:-3].replace('-', '_')
                if norm in loaded or norm in loading: return
                if fn not in ko:
                    failures.append(('missing-file', pname, fn)); return
                loading.add(norm)
                for kind, targets in soft.get(norm, []):
                    if kind != 'pre:': continue
                    for t in targets:
                        tn = t.replace('-', '_')
                        if tn in loaded: continue
                        if tn in by_norm: load_one(by_norm[tn])
                        else: failures.append(('softdep-missing', pname, fn, t))
                for d in dep.get(fn, []): load_one(d)
                exports, undef, weak = elf_syms(ko[fn])
                dup = sorted(s for s in exports if s in provided)
                missing = sorted(s for s in undef
                                 if s not in kernel_exports and s not in provided and s not in exports)
                weak_missing[0] += len([s for s in weak
                                        if s not in kernel_exports and s not in provided])
                if dup:
                    failures.append(('dup-export', pname, fn, dup))
                elif missing:
                    failures.append(('undef', pname, fn, missing))
                else:
                    loaded[norm] = fn
                    for s in exports: provided[s] = fn
                    for kind, targets in soft.get(norm, []):
                        if kind != 'post:': continue
                        for t in targets:
                            tn = t.replace('-', '_')
                            if tn in loaded: continue
                            if tn in by_norm: load_one(by_norm[tn])
                            else: failures.append(('softdep-missing', pname, fn, t))
                loading.discard(norm)
            for fn in load: load_one(fn)
            counts.append((pname, len(load), len(loaded) - start))
        return failures, counts, len(loaded), weak_missing[0]
    old_fail, old_counts, old_loaded, _ = simulate(
        [('ramdisk', ram_part), ('vendor_dlkm', vd_part_old), ('odm_dlkm', odm_part)])
    log('pre-fix simulation failures (modeling proof):', old_fail, 'counts', old_counts)
    assert [(f[0], f[2]) for f in old_fail] == [
        ('dup-export', 'trusted_mem.ko'),
        ('softdep-missing', 'mali_kbase_mt6895_a16w.ko'),
        ('undef', 'rust_binder.ko')], old_fail
    assert len([f for f in old_fail if f[0] == 'dup-export'][0][3]) == 18
    assert len([f for f in old_fail if f[0] == 'undef'][0][3]) == 2
    new_fail, new_counts, new_loaded, weak_n = simulate(
        [('ramdisk', ram_part), ('vendor_dlkm', vd_part_new), ('odm_dlkm', odm_part)])
    log('v15 simulation failures:', new_fail, 'per-partition (name, load lines, newly loaded)',
        new_counts, 'total loaded', new_loaded, 'weak-undef-missing(allowed)', weak_n)
    assert new_fail == [], new_fail
    log('load closure simulation 0 failures incl. duplicate-export modeling PASS')
    shutil.rmtree(vd_stage, ignore_errors=True); shutil.rmtree(vd_verify, ignore_errors=True)
    shutil.rmtree(odm_stage, ignore_errors=True)

    # ---------- 6. flash-mac.sh (prechecks + Tian order) + mock tests ----------
    log('--- 6. flash-mac.sh ---')
    flash_text = r'''#!/bin/bash
# rembrandt 6.12 v15 一键刷机（Mac）
# 顺序（Tian 定版）：预检(fastbootd 查槽位/解锁/snapshot/分区尺寸+resize)
#   -> bootloader 刷 boot/vendor_boot -> fastbootd 刷 vendor_dlkm/odm_dlkm -> reboot
# 任一检查/刷写失败：非零退出、不 reboot、停在当前模式等人工处理。
set -u
cd "$(dirname "$0")"
BOOT_IMG=boot-6.12-bakasu-v3.img
VENDOR_BOOT_IMG=vendor_boot-6.12-v15.img
VENDOR_DLKM_IMG=vendor_dlkm.img
ODM_DLKM_IMG=odm_dlkm.img
VENDOR_DLKM_TARGET=67108864
ODM_DLKM_TARGET=4194304
WAIT_SECS=${WAIT_SECS:-120}
FB=$(command -v fastboot || echo ../platform-tools/fastboot)
ADB=$(command -v adb || echo ../platform-tools/adb)
die() { echo "错误：$*" >&2; echo "已停止，未 reboot。不要手动重启，先看上面报错。" >&2; exit 1; }
[ -x "$FB" ] || die "找不到可执行的 fastboot（PATH 或 ../platform-tools/fastboot）"
[ -x "$ADB" ] || die "找不到可执行的 adb（PATH 或 ../platform-tools/adb）"
echo "== 本地预检：文件 + SHA256 =="
for f in "$BOOT_IMG" "$VENDOR_BOOT_IMG" "$VENDOR_DLKM_IMG" "$ODM_DLKM_IMG" SHA256SUMS; do
  [ -f "$f" ] || die "缺文件 $f"
done
if command -v shasum >/dev/null 2>&1; then
  shasum -a 256 -c SHA256SUMS || die "SHA256 校验失败，包已损坏/被改，不要刷"
elif command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c SHA256SUMS || die "SHA256 校验失败，包已损坏/被改，不要刷"
else
  die "没有 shasum/sha256sum，无法校验"
fi
getvar() { "$FB" getvar "$1" 2>&1 | sed -n "s/^$1: //p" | tr -d '\r' | head -n 1; }
fb_present() { [ -n "$("$FB" devices 2>/dev/null)" ]; }
wait_fastboot() { # $1=期望 is-userspace(yes/no) $2=说明
  i=0
  while [ "$i" -lt "$WAIT_SECS" ]; do
    if fb_present && [ "$(getvar is-userspace)" = "$1" ]; then return 0; fi
    sleep 1; i=$((i + 1))
  done
  die "等待$2超时（${WAIT_SECS}s）：检查 USB 线/驱动，手机应在 fastboot 界面"
}
check_common() {
  slot=$(getvar current-slot); [ "$slot" = "a" ] || die "current-slot=$slot，不是 a，停（本包只刷 a 槽）"
  unlocked=$(getvar unlocked); [ "$unlocked" = "yes" ] || die "unlocked=$unlocked，未解锁，停"
}
part_size() { # $1=分区名，输出十进制字节数
  v=$(getvar "partition-size:$1"); [ -n "$v" ] || die "读不到 partition-size:$1"
  printf '%d' "$v" 2>/dev/null || die "partition-size:$1 值异常：$v"
}
ensure_size() { # $1=分区 $2=目标字节
  cur=$(part_size "$1")
  echo "$1 当前 $cur 字节，目标 $2"
  if [ "$cur" -lt "$2" ]; then
    echo "resize $1 -> $2"
    "$FB" resize-logical-partition "$1" "$2" || die "resize $1 失败"
    cur=$(part_size "$1")
    [ "$cur" -ge "$2" ] || die "resize 后 $1 仍只有 $cur < $2"
  fi
}
flash_retry() { # $1=分区 $2=镜像
  i=1
  while [ "$i" -le 3 ]; do
    if "$FB" flash "$1" "$2"; then return 0; fi
    echo "flash $1 第 $i 次失败，重试…"
    sleep 2; i=$((i + 1))
  done
  die "flash $1 连续 3 次失败（镜像 $2）。已刷的分区与未刷的不成套，不要重启，停在 fastboot 处理"
}
echo "== 等设备（adb 系统内或 fastboot 均可，超时 ${WAIT_SECS}s）=="
i=0; mode=""
while [ "$i" -lt "$WAIT_SECS" ]; do
  if fb_present; then mode=fastboot; break; fi
  if [ "$("$ADB" get-state 2>/dev/null)" = "device" ]; then mode=adb; break; fi
  sleep 1; i=$((i + 1))
done
[ -n "$mode" ] || die "等设备超时：手机开机进系统开 USB 调试，或手动进 fastboot 后重跑"
echo "== 预检：进 fastbootd 查 snapshot/分区尺寸（此时还没刷任何分区）=="
if [ "$mode" = "adb" ]; then
  "$ADB" reboot fastboot || die "adb reboot fastboot 失败"
else
  if [ "$(getvar is-userspace)" != "yes" ]; then
    "$FB" reboot fastboot || die "fastboot reboot fastboot（进 fastbootd）失败"
  fi
fi
wait_fastboot yes "fastbootd"
check_common
snap=$(getvar snapshot-update-status)
[ "$snap" = "none" ] || die "snapshot-update-status=$snap，不是 none，有未完成的 OTA 合并，停"
ensure_size vendor_dlkm_a "$VENDOR_DLKM_TARGET"
ensure_size odm_dlkm_a "$ODM_DLKM_TARGET"
echo "== bootloader 刷 boot/vendor_boot =="
"$FB" reboot bootloader || die "reboot bootloader 失败（尚未刷任何分区）"
wait_fastboot no "bootloader"
check_common
flash_retry boot_a "$BOOT_IMG"
flash_retry vendor_boot_a "$VENDOR_BOOT_IMG"
echo "== fastbootd 刷 dlkm =="
"$FB" reboot fastboot || die "reboot fastboot 失败（boot/vendor_boot 已刷、dlkm 未刷，不要重启进系统，手动进 fastbootd 补刷 dlkm）"
wait_fastboot yes "fastbootd"
check_common
snap=$(getvar snapshot-update-status)
[ "$snap" = "none" ] || die "snapshot-update-status=$snap（boot 已刷、dlkm 未刷，不要重启进系统）"
vd_size=$(part_size vendor_dlkm_a); vd_img=$(wc -c < "$VENDOR_DLKM_IMG" | tr -d ' ')
[ "$vd_size" -ge "$vd_img" ] || die "vendor_dlkm_a $vd_size < 镜像 $vd_img（boot 已刷，不要重启进系统）"
od_size=$(part_size odm_dlkm_a); od_img=$(wc -c < "$ODM_DLKM_IMG" | tr -d ' ')
[ "$od_size" -ge "$od_img" ] || die "odm_dlkm_a $od_size < 镜像 $od_img（boot 已刷，不要重启进系统）"
flash_retry vendor_dlkm_a "$VENDOR_DLKM_IMG"
flash_retry odm_dlkm_a "$ODM_DLKM_IMG"
echo "== 全部刷完，开机 =="
"$FB" reboot || die "四件已刷完但 reboot 命令失败，长按电源手动开机"
echo "完成。首启验收见 README-首刷.md v15 总览。"
'''
    (V15 / 'flash-mac.sh').write_text(flash_text)
    os.chmod(V15 / 'flash-mac.sh', 0o755)
    run(['bash', '-n', str(V15 / 'flash-mac.sh')])
    log('flash-mac.sh bash -n PASS, lines', len(flash_text.splitlines()))

    # mock-device tests for flash-mac.sh (no real device touched)
    sums_map = {'boot-6.12-bakasu-v3.img': sha(boot3), 'vendor_boot-6.12-v15.img': sha(vb15),
                'vendor_dlkm.img': sha(vd_new), 'odm_dlkm.img': sha(odm)}
    mock_adb = r'''#!/bin/bash
echo "adb $*" >> "$MOCK_LOG"
mode=$(cat "$MOCK_STATE/mode")
case "$1" in
  get-state) [ "$mode" = system ] && echo device || exit 1 ;;
  reboot) [ "$2" = fastboot ] && echo fastbootd > "$MOCK_STATE/mode" ;;
esac
exit 0
'''
    mock_fb = r'''#!/bin/bash
echo "fastboot $*" >> "$MOCK_LOG"
mode=$(cat "$MOCK_STATE/mode")
case "$1" in
  devices) [ "$mode" != system ] && echo "MOCK123 fastboot" ;;
  getvar)
    case "$2" in
      is-userspace) [ "$mode" = fastbootd ] && echo "is-userspace: yes" >&2 || echo "is-userspace: no" >&2 ;;
      current-slot) echo "current-slot: a" >&2 ;;
      unlocked) echo "unlocked: yes" >&2 ;;
      snapshot-update-status) echo "snapshot-update-status: ${MOCK_SNAPSHOT:-none}" >&2 ;;
      partition-size:vendor_dlkm_a) printf 'partition-size:vendor_dlkm_a: 0x%x\n' "$(cat "$MOCK_STATE/vd_size")" >&2 ;;
      partition-size:odm_dlkm_a) printf 'partition-size:odm_dlkm_a: 0x%x\n' "$(cat "$MOCK_STATE/od_size")" >&2 ;;
    esac ;;
  reboot)
    case "${2:-}" in
      bootloader) echo bootloader > "$MOCK_STATE/mode" ;;
      fastboot) echo fastbootd > "$MOCK_STATE/mode" ;;
      "") echo system > "$MOCK_STATE/mode" ;;
    esac ;;
  resize-logical-partition)
    [ "$2" = vendor_dlkm_a ] && echo "$3" > "$MOCK_STATE/vd_size"
    [ "$2" = odm_dlkm_a ] && echo "$3" > "$MOCK_STATE/od_size" ;;
  flash)
    [ "${MOCK_FAIL_FLASH:-}" = "$2" ] && { echo "FAILED (mock)" >&2; exit 1; }
    [ -f "$3" ] || exit 1 ;;
esac
exit 0
'''
    def mock_run(name, env_extra=None, bad_sums=False):
        td = pathlib.Path(tempfile.mkdtemp(prefix='v15-mock-'))
        pkgd, bind, state = td / 'pkg', td / 'bin', td / 'state'
        for d in (pkgd, bind, state): d.mkdir()
        shutil.copy2(V15 / 'flash-mac.sh', pkgd / 'flash-mac.sh')
        for fn in sums_map: os.symlink(V15 / fn, pkgd / fn)
        sums = ''.join(f"{('0' * 64 if bad_sums and fn == 'odm_dlkm.img' else h)}  {fn}\n"
                       for fn, h in sums_map.items())
        (pkgd / 'SHA256SUMS').write_text(sums)
        for fn, txt in (('adb', mock_adb), ('fastboot', mock_fb)):
            (bind / fn).write_text(txt); os.chmod(bind / fn, 0o755)
        (state / 'mode').write_text('system')
        (state / 'vd_size').write_text('19460096'); (state / 'od_size').write_text('348160')
        mlog = td / 'mock.log'; mlog.write_text('')
        env = dict(os.environ, PATH=f"{bind}:{os.environ['PATH']}", MOCK_STATE=str(state),
                   MOCK_LOG=str(mlog), WAIT_SECS='15')
        if env_extra: env.update(env_extra)
        r = subprocess.run(['bash', 'flash-mac.sh'], cwd=pkgd, env=env,
                           capture_output=True, text=True, timeout=120)
        lines = mlog.read_text().splitlines()
        flashes = [l.split()[2] for l in lines if l.startswith('fastboot flash ')]
        log(f'mock {name}: rc={r.returncode} flashes={flashes}')
        shutil.rmtree(td, ignore_errors=True)
        return r, lines, flashes
    r, lines, flashes = mock_run('success-from-adb-small-partitions')
    assert r.returncode == 0, r.stdout + r.stderr
    assert flashes == ['boot_a', 'vendor_boot_a', 'vendor_dlkm_a', 'odm_dlkm_a'], flashes
    assert any('resize-logical-partition vendor_dlkm_a 67108864' in l for l in lines)
    assert any('resize-logical-partition odm_dlkm_a 4194304' in l for l in lines)
    assert lines.index([l for l in lines if 'resize-logical-partition vendor_dlkm_a' in l][0]) \
        < lines.index([l for l in lines if l.startswith('fastboot flash boot_a')][0])
    assert lines[-1] == 'fastboot reboot', lines[-3:]
    log('mock success: resize before flash, order boot/vendor_boot/dlkm, final reboot PASS')
    r, lines, flashes = mock_run('snapshot-merging', {'MOCK_SNAPSHOT': 'merging'})
    assert r.returncode != 0 and flashes == [] and 'fastboot reboot' not in lines
    log('mock snapshot!=none: nonzero exit, zero flashes, no reboot PASS')
    r, lines, flashes = mock_run('vendor_boot-flash-fails', {'MOCK_FAIL_FLASH': 'vendor_boot_a'})
    assert r.returncode != 0 and flashes == ['boot_a'] + ['vendor_boot_a'] * 3, flashes
    assert 'fastboot reboot' not in lines
    log('mock flash failure: 3 retries, nonzero exit, dlkm untouched, no reboot PASS')
    r, lines, flashes = mock_run('bad-sha256', bad_sums=True)
    assert r.returncode != 0 and lines == [], lines
    log('mock SHA mismatch: nonzero exit before touching device PASS')

    # ---------- 7. README v15 overview + history banner ----------
    log('--- 7. README ---')
    marker = '<!-- V15-HISTORY-BELOW -->'
    old_readme = (PKG / 'README-首刷.md').read_text() if (PKG / 'README-首刷.md').exists() else ''
    if marker in old_readme:
        history = old_readme.split(marker, 1)[1].lstrip('\n')
    else:
        hist = old_readme
        bad = ('- vendor_boot 用 vendor_boot-6.12-v14.img，与 v12 逐字节相同'
               '（sha256 27f630bbd8f57d854d80fc542e0f5603bb80d1f1a4bc7c8638d5219bb963c398），'
               'v12 已删勿刷。五条核完无必修项，v14 为验证版改名，避免刷错旧包。')
        fixed = ('- （本节原称 v14，实为 v13 改名版：与 v12 逐字节相同，sha256 27f630bb…c398，'
                 '已删勿刷。真 v14 是文末 mt6375 chg interrupts 修复版 sha256 8dd607b9…bf2，'
                 '亦已被 v15 取代。）五条核完无必修项。')
        assert bad in hist; hist = hist.replace(bad, fixed)
        assert '刷 dtbo_a' in hist
        hist = hist.replace('修复：新增 dtbo-6.12.img（stock overlay + 两个 regulators compatible），刷 dtbo_a。',
                            '修复：新增 dtbo-6.12.img（stock overlay + 两个 regulators compatible），刷 dtbo_a。【已撤销：刷后黑屏，勿刷 dtbo，见二刷修正】')
        hist = hist.replace('顺序：fastboot flash dtbo_a dtbo-6.12.img（bootloader），其余同前。',
                            '顺序：~~fastboot flash dtbo_a dtbo-6.12.img~~【已撤销，勿执行】，其余同前。')
        history = ('# 历史记录（v14 及以前，勿照执行）\n\n'
                   '> 以下全部是旧版本记录，文件名/sha/顺序多已过期或撤销，只作溯源。'
                   '当前刷法只看本文顶部 v15 总览。\n\n' + hist)
    assert '与 v12 逐字节相同（sha256 27f630bb' not in history
    top = f'''# rembrandt 6.12 首刷包 v15（2027-01-02，只打包未刷）

## v15 总览（当前唯一刷法，历史节在文末勿照执行）

刷 4 件（a 槽）：

| 文件 | 大小 | sha256 |
|---|---|---|
| boot-6.12-bakasu-v3.img | {len(boot3)} | {sha(boot3)} |
| vendor_boot-6.12-v15.img | {len(vb15)} | {sha(vb15)} |
| vendor_dlkm.img | {len(vd_new)} | {sha(vd_new)} |
| odm_dlkm.img | {len(odm)} | {sha(odm)} |

不刷：dtbo（保持 stock，自编 dtbo 黑屏已撤销）、vbmeta 三件套、system/product/vendor。勿格式化 /data。
已知缺失：快充不启动、DC 调光无、camera 传感器/指纹/功放（tfa9874）未 port。root 为 BakaSU，selinux permissive。

### 前提（缺一停，不要刷）
1. 当前槽 a、bootloader 已解锁、snapshot-update-status=none（脚本预检会查，不对自动停）。
2. vbmeta_a flags=3（verification+verity disabled）：四件镜像无 AVB footer，全靠它跳过校验。
   禁止恢复原厂 vbmeta、禁止重新上锁后开机，否则四件全拒。校验法（现系统 root shell）：
   `dd if=/dev/block/by-name/vbmeta_a of=/sdcard/vbmeta_a.img bs=4096 count=1` 后
   `python3 -c "import struct;d=open('/sdcard/vbmeta_a.img','rb').read();print(d[:4],struct.unpack_from('>I',d,120)[0])"`
   输出须为 `b'AVB0' 3`（flags 在 vbmeta header 偏移 120；本地 stock vbmeta_a 实测同法得 3）。
3. 逻辑分区尺寸：vendor_dlkm_a 扩到 67108864、odm_dlkm_a 扩到 4194304（fastbootd 里
   resize-logical-partition；已扩容则跳过）。脚本预检会自动查尺寸、不足先 resize 再刷。
4. 先备份（现系统 root shell，至少 boot_a/vendor_boot_a/dtbo_a/vbmeta 三件套/两 dlkm 的 a 槽原镜像）。

### 刷序（Tian 定版，脚本与本文一致）
Mac 一键：`bash flash-mac.sh`（本地先验文件+SHA256SUMS，再进 fastbootd 预检
current-slot/unlocked/is-userspace/snapshot-update-status/partition-size 并按需 resize；
任一失败非零退出、不 reboot）。手动等价顺序：
1. fastbootd 预检 + resize（见前提 1/3，`adb reboot fastboot` 进入，is-userspace 须 yes）。
2. bootloader（`fastboot reboot bootloader`）：`fastboot flash boot_a boot-6.12-bakasu-v3.img`、
   `fastboot flash vendor_boot_a vendor_boot-6.12-v15.img`。
3. fastbootd（`fastboot reboot fastboot`）：`fastboot flash vendor_dlkm_a vendor_dlkm.img`、
   `fastboot flash odm_dlkm_a odm_dlkm.img`。
4. `fastboot reboot`。
中途失败不要重启进系统：boot 已刷而 dlkm 未刷（或反之）是不成套半刷态，停在 fastboot 补齐或回滚。

### v15 修了什么（相对 v14，证据 logs/preflight-v15-*.log）
- DT base 纯加/前置 compatible（旧名保留）：usb_boost_manager 前置 mediatek,mt6895-usb-boost
  + mediatek,usb-boost；mt_soc_offload_common 加 mediatek,mt-soc-offload-common；
  vdec/venc 加 generic mediatek,vcodec-dec/enc；jpgdec0 加 mediatek,jpgdec；
  imgsys_fw 加 mediatek,imgsys-isp71。另加 25 条连字符双胞胎属性（gpueb/mmlsys_config/
  protected-memory-allocator/pd_adapter/emimpu/spmi_pmif_mpu，值 raw 抄下划线版）。
  **vcodec generic 与 imgsys-isp71 的 match-data 是否适配 mt6895 待实机 probe log 验证**
  （dmesg 查 vcodec/imgsys/jpgdec/usb_boost probe 成功或报错；不适配再走 CI 补 mt6895 变体）。
- vendor_boot vendor ramdisk table entry 补写（size=ramdisk_size、offset=0、type=1 PLATFORM；
  v14 该段全零与 header 矛盾）。ramdisk 与 v14 逐字节相同。
- boot 零填充至 67108864（覆写分区尾旧 AVB footer 残留），kernel/ramdisk/cmdline 不变，故升名 v3。
- vendor_dlkm modules.load 删 trusted_mem.ko（与 tmem_ffa 重复导出 18 符号、必加载失败）、
  删 rust_binder.ko（2 符号被 bakasu 内核裁掉、必 unknown symbol；C 版 binder 内建不受影响）；
  modules.softdep 删 4 条悬空（mediatek-drm 旧名、mt6687-core、mt6397、memory_group_manager）。
- flash-mac.sh 加全套预检/resize/失败即停；本文顶部重写，旧顺序/旧文件名只在历史节。

### 首启验收 + 观察清单
进桌面、触控、Wi-Fi、充电/电量（慢充预期）、亮度、声音、基带、重启再进。
抓 log：`adb logcat -d > logcat.txt`；`adb shell dmesg > dmesg.txt`。
- **thermal**：thermal-ntc1-3/tsx 四热区仍无传感器驱动（DT 未改，无 io-channels 依据不编值）；
  查 HyperOS thermal HAL 是否 crash-loop：`adb logcat -d | grep -i thermal` 看反复重启/报错，
  `adb shell cat /sys/class/thermal/thermal_zone*/type` 与 temp 对照。
- vcodec/imgsys/jpgdec/usb_boost/offload probe（见上 match-data 待验证）；视频硬解、JPEG、USB 带宽 boost。
- 卡一屏等看门狗自动重启抓 pstore，勿长按电源硬关机丢 RAM 日志；挂 /data 失败勿格式化。

### 回滚（模式写明）
1. bootloader：`fastboot flash boot_a boot_a.img`、`fastboot flash vendor_boot_a vendor_boot_a.img`（备份）。
2. fastbootd（`fastboot reboot fastboot`）：`fastboot flash vendor_dlkm_a vendor_dlkm_a.img`、
   `fastboot flash odm_dlkm_a odm_dlkm_a.img`（备份）；shrink 回 19460096/348160 可选
   （被拒可保留扩容尺寸，刷原镜像也能开机）。dtbo/vbmeta 本包未动，无需回滚。
3. `fastboot reboot`。

{marker}
'''
    readme_text = top + history
    (V15 / 'README-首刷.md').write_text(readme_text)
    log('README v15 overview written, history banner + dtbo revocation + sha contradiction fixed,'
        ' total lines', len(readme_text.splitlines()))

    # ---------- 8. package + SHA256SUMS + zip + final verify ----------
    log('--- 8. package update ---')
    PKG.mkdir(parents=True, exist_ok=True)
    for fn, data in [('boot-6.12-bakasu-v3.img', boot3), ('vendor_boot-6.12-v15.img', vb15),
                     ('vendor_dlkm.img', vd_new), ('odm_dlkm.img', odm)]:
        (PKG / fn).write_bytes(data)
    shutil.copy2(V15 / 'README-首刷.md', PKG / 'README-首刷.md')
    shutil.copy2(V15 / 'flash-mac.sh', PKG / 'flash-mac.sh')
    os.chmod(PKG / 'flash-mac.sh', 0o755)
    for old in ('boot-6.12-bakasu-v2.img', 'vendor_boot-6.12-v14.img'):
        p = PKG / old
        if p.exists(): p.unlink(); log('removed old', old)
    names = ['boot-6.12-bakasu-v3.img', 'vendor_boot-6.12-v15.img', 'vendor_dlkm.img', 'odm_dlkm.img']
    sums = ''.join(f"{sha((PKG / n).read_bytes())}  {n}\n" for n in names)
    (PKG / 'SHA256SUMS').write_text(sums)
    log('SHA256SUMS:\n' + sums.rstrip())
    run(['sha256sum', '-c', 'SHA256SUMS'], cwd=PKG)
    expect_files = sorted(names + ['README-首刷.md', 'flash-mac.sh', 'SHA256SUMS'])
    actual_files = sorted(p.name for p in PKG.iterdir() if p.is_file())
    assert actual_files == expect_files, actual_files
    log('package files exactly v15 set:', actual_files)
    # final readback from package copies
    pkg_vb = (PKG / 'vendor_boot-6.12-v15.img').read_bytes()
    assert vb_header(pkg_vb) == h15
    assert struct.unpack_from('<III', pkg_vb, table_off) == (ram_size, 0, 1)
    assert boot_header((PKG / 'boot-6.12-bakasu-v3.img').read_bytes()) == bh2
    run(['bash', '-n', str(PKG / 'flash-mac.sh')])
    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as z:
        for fn in expect_files:
            zi = zipfile.ZipInfo(f'rembrandt-612-first-flash/{fn}', date_time=(2027, 1, 2, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o755 if fn == 'flash-mac.sh' else 0o644) << 16
            z.writestr(zi, (PKG / fn).read_bytes())
    with zipfile.ZipFile(ZIP) as z:
        assert z.namelist() == [f'rembrandt-612-first-flash/{fn}' for fn in expect_files]
        for fn in expect_files:
            assert z.read(f'rembrandt-612-first-flash/{fn}') == (PKG / fn).read_bytes(), fn
    log('zip', ZIP, 'size', ZIP.stat().st_size, 'sha256', sha(ZIP.read_bytes()),
        'contents byte-identical to package PASS')
    log('ALL CHECKS PASS (no flashing)')
    return {'boot3': sha(boot3), 'vb15': sha(vb15), 'vd': sha(vd_new), 'odm': sha(odm),
            'zip': sha(ZIP.read_bytes())}

if __name__ == '__main__':
    try:
        result = main()
        log('RESULT', result)
    except BaseException as e:
        log('FAILED', repr(e))
        (B / 'logs/preflight-v15.log').write_text('\n'.join(LOG) + '\n')
        raise
    (B / 'logs/preflight-v15.log').write_text('\n'.join(LOG) + '\n')
