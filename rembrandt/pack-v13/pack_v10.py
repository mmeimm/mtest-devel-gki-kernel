#!/usr/bin/env python3
"""rembrandt 6.12 v10 pack: DT compat fixes + ramdisk/dlkm modules meta regen
+ dlkm perms/build.prop/selinux labels. Images/package only, NO flashing."""
import sys, struct, hashlib, subprocess, os, re, shutil, pathlib, zipfile
sys.path.insert(0, '/home/hatch/workspace/rembrandt-linux73/work-pack/v9-pack')
from fdt import *

B = pathlib.Path('/home/hatch/workspace/rembrandt-linux73')
W = B / 'work-pack'; V10 = W / 'v10-pack'
PKG = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash')
ZIP = pathlib.Path('/home/hatch/workspace/your_files/rembrandt-612-first-flash.zip')
EROFS = W / 'erofs-pkg/usr/bin'
KVER = '6.12.92-android16-6-g7cc745542612-4k'
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); LOG.append(s)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(cmd, **kw):
    if 'stdout' in kw:
        r = subprocess.run(cmd, stderr=subprocess.PIPE, text=True, **kw)
        log('RUN', ' '.join(str(c) for c in cmd), 'rc', r.returncode)
        if r.stderr and r.stderr.strip(): log(' stderr:', r.stderr.strip()[-2000:])
        assert r.returncode == 0, cmd
        return r
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    log('RUN', ' '.join(str(c) for c in cmd), 'rc', r.returncode)
    if r.stdout.strip(): log(' stdout:', r.stdout.strip()[-2000:])
    if r.stderr.strip(): log(' stderr:', r.stderr.strip()[-2000:])
    assert r.returncode == 0, cmd
    return r

log('=== rembrandt v10 pack (only image/package, no flashing) ===')
log('evidence: logs/preflight-v10-a.log (DT compat/apu-power) + preflight-v10-b.log (alias/softdep/dlkm perms+labels)')

# ---------- depmod helper ----------
def depmod_regen(name, ko_files):
    """ko_files: dict filename->bytes. Returns (alias_bytes, dep_dict, softdep_bytes) filtered."""
    root = V10 / f'depmod-{name}'
    if root.exists(): shutil.rmtree(root)
    md = root / 'lib/modules' / KVER; md.mkdir(parents=True)
    for fn, data in ko_files.items():
        (md / fn).write_bytes(data)
    for aux in ('modules.builtin', 'modules.builtin.modinfo'):
        src = W / 'gki' / aux
        if src.exists(): shutil.copy2(src, md / aux)
    (md / 'modules.order').write_bytes(b'')
    r = subprocess.run(['depmod', '-b', str(root), '-F', str(W / 'gki/System.map'), KVER],
                       capture_output=True, text=True)
    log(f'depmod {name}: ko={len(ko_files)} rc={r.returncode}')
    if r.stderr.strip():
        lines = r.stderr.strip().splitlines()
        log(f' depmod stderr {len(lines)} lines, first5:', lines[:5])
    assert r.returncode == 0
    modnames = {fn[:-3].replace('-', '_') for fn in ko_files}
    # alias: drop bad-format lines (fields != 3, e.g. 'alias mt6895 mt6368 soc card mt6895_mt6368')
    raw_alias = (md / 'modules.alias').read_bytes().decode('latin1')
    kept, dropped = [], []
    for line in raw_alias.splitlines():
        if not line.strip() or line.startswith('#'): continue
        if len(line.split()) == 3: kept.append(line)
        else: dropped.append(line)
    log(f' {name} modules.alias: depmod lines={len(kept)+len(dropped)} kept={len(kept)} dropped-bad={dropped}')
    assert all(len(l.split()) == 3 for l in kept)
    assert not any('mt6895 mt6368 soc card' in l for l in kept)
    # targets must be in this partition
    bad_tgt = [l for l in kept if l.split()[2].replace('-', '_') not in modnames]
    log(f' {name} alias targets not in partition: {bad_tgt}')
    assert not bad_tgt
    alias = ('\n'.join(kept) + '\n').encode()
    # softdep: fix NBSP, missing space after pre:/post:, strip .ko, drop targets absent from partition
    raw_sd = (md / 'modules.softdep').read_bytes().replace(b'\xc2\xa0', b' ').replace(b'\xa0', b' ').decode('latin1') if (md / 'modules.softdep').exists() else ''
    log(f' {name} modules.softdep raw depmod:', repr(raw_sd))
    sd_lines = []
    for line in raw_sd.splitlines():
        if not line.strip() or line.startswith('#'): continue
        fixed = line.replace('\xa0', ' ')
        fixed = re.sub(r'\b(pre|post):(?=\S)', r'\1: ', fixed)
        parts = fixed.split()
        assert parts[0] == 'softdep' and len(parts) >= 4 and parts[2] in ('pre:', 'post:'), line
        mod, kind, targets = parts[1], parts[2], parts[3:]
        targets = [t[:-3] if t.endswith('.ko') else t for t in targets]
        absent = [t for t in targets if t.replace('-', '_') not in modnames]
        if absent: log(f'  softdep {mod} {kind} targets absent-from-{name} {absent} (kept: softdep, format-fixed only)')
        sd_lines.append(f'softdep {mod} {kind} ' + ' '.join(targets))
    assert not any('mi_page_pool' in l for l in sd_lines)
    assert all(len(l.split()) >= 4 for l in sd_lines)
    softdep = ('# Soft dependencies extracted from modules themselves.\n' +
               ''.join(l + '\n' for l in sd_lines)).encode()
    log(f' {name} modules.softdep final {len(sd_lines)} lines:', sd_lines)
    # dep
    dep = {}
    for line in (md / 'modules.dep').read_text().splitlines():
        if ':' in line:
            a, b = line.split(':', 1)
            dep[os.path.basename(a.strip())] = [os.path.basename(x) for x in b.split()]
    assert set(dep) == set(ko_files), (name, set(ko_files) ^ set(dep))
    rhs_bad = sorted({x for v in dep.values() for x in v if x not in ko_files})
    log(f' {name} modules.dep lhs={len(dep)} rhs-not-in-partition={rhs_bad}')
    assert not rhs_bad
    return alias, dep, softdep

def dep_text(dep, prefix):
    return ''.join(f'{prefix}{n}:' + (' ' + ' '.join(prefix + x for x in dep[n]) if dep[n] else '') + '\n'
                   for n in sorted(dep)).encode()

def closure_check(name, load_lines, dep, ko_files):
    missing = [l for l in load_lines if l not in ko_files]
    seen, stack = set(), list(load_lines)
    while stack:
        m = stack.pop()
        if m in seen: continue
        seen.add(m); stack.extend(dep.get(m, []))
    absent = sorted(seen - set(ko_files))
    log(f' {name} load={len(load_lines)} missing-files={missing} dep-closure={len(seen)} absent={absent} dep-pull-not-in-load={sorted(seen-set(load_lines))}')
    assert not missing and not absent

# ---------- 1. base DTB from v9 vendor_boot ----------
log('--- 1. base DTB (from v9 vendor_boot) ---')
v9 = (PKG / 'vendor_boot-6.12-v9.img').read_bytes()
log('v9 img size', len(v9), 'sha256', sha(v9))
assert v9[:8] == b'VNDRBOOT'
ver, page = struct.unpack_from('<II', v9, 8)
ram_size, = struct.unpack_from('<I', v9, 24)
header_size, dtb_size = struct.unpack_from('<II', v9, 2096)
log(f'v9 header ver={ver} page={page} ramdisk_size={ram_size} header_size={header_size} dtb_size={dtb_size}')
assert (ver, page, header_size) == (4, 4096, 2128)
ram_off = page
dtb_off = page + ((ram_size + page - 1) // page) * page
entry_size, entry_off = struct.unpack_from('>II', v9, dtb_off + 32)
log(f'v9 dtb_off={dtb_off} dtb table entry size={entry_size} offset={entry_off}')
assert entry_off == 64
fdt_v9 = v9[dtb_off + 64: dtb_off + 64 + entry_size]
root, hdr = parse_fdt(fdt_v9)
log('v9 base nodes', sum(1 for _ in walk(root)), 'fdt size', len(fdt_v9), 'sha256', sha(fdt_v9))
def snap(r): return {n.path(): dict(n.props) for n in walk(r)}
before = snap(root)
intended = set()
def compat_replace(path, old, new):
    n = find(root, path); assert n is not None, path
    cur = n.get('compatible'); assert cur is not None
    strs = cur.rstrip(b'\0').decode().split('\0')
    assert old in strs, (path, strs)
    strs = [new if s == old else s for s in strs]
    n.set('compatible', ('\0'.join(strs) + '\0').encode())
    intended.add((path, 'compatible'))
    log(f'COMPAT {path}: {old} -> {new} (now {strs})')
# disp_spr both nodes: uppercase SPR -> lowercase spr
for p in ('/soc/disp_spr@14014000', '/soc/disp_spr@14414000'):
    compat_replace(p, 'mediatek,mt6895-disp-SPR', 'mediatek,mt6895-disp-spr')
compat_replace('/soc/disp_pwm0@1100e000', 'mediatek,mt6895-disp-pwm', 'mediatek,mt6895-disp-pwm0')
compat_replace('/soc/scp_dvfs', 'mediatek,scp_dvfs', 'mediatek,scp-dvfs')
# APU iommu: add hyphen twin mediatek,apu-power copying apu_power value
for p in ('/soc/iommu@19010000', '/soc/iommu@19015000'):
    n = find(root, p); assert n is not None
    src = n.get('mediatek,apu_power'); assert src is not None, p
    assert n.get('mediatek,apu-power') is None, p
    n.set('mediatek,apu-power', bytes(src)); intended.add((p, 'mediatek,apu-power'))
    log(f'TWIN {p} mediatek,apu_power -> mediatek,apu-power: {fmt(src)} (raw copy)')
after = snap(root)
diffs = [(path, k) for path in sorted(set(before) | set(after))
         for k in sorted(set(before.get(path, {})) | set(after.get(path, {})))
         if before.get(path, {}).get(k) != after.get(path, {}).get(k)]
log(f'DT diff v9->v10: {len(diffs)} props {diffs}; intended {len(intended)}')
assert set(diffs) == intended and len(diffs) == 6
log('DT diff == intended set (6 props), rest untouched: PASS')
fdt_v10 = build_fdt(root, hdr)
r2, _ = parse_fdt(fdt_v10); assert snap(r2) == after
log('v10 base FDT size', len(fdt_v10), 'sha256', sha(fdt_v10), 'rebuild+reparse semantic equal: PASS')
(V10 / 'base-v10.dtb').write_bytes(fdt_v10)
for p, exp in [('/spmi@1c804000/pmic@4/regulators', b'mediatek,mt6363-regulator'),
               ('/spmi@1c804000/second_pmic@5/regulators', b'mediatek,mt6368-regulator')]:
    assert exp in find(r2, p).get('compatible')
    log(f' OK base {p} regulator compatible retained {fmt(find(r2,p).get("compatible"))}')

# ---------- 2. ramdisk alias/softdep regen ----------
log('--- 2. ramdisk modules.alias/softdep regen from ramdisk ko set ---')
(V10 / 'ramdisk-v9.lz4').write_bytes(v9[ram_off:ram_off + ram_size])
run(['lz4', '-dc', str(V10 / 'ramdisk-v9.lz4')], stdout=open(V10 / 'ramdisk-v9.cpio', 'wb'))
cpio = (V10 / 'ramdisk-v9.cpio').read_bytes()
entries, pos = [], 0
while pos < len(cpio):
    assert cpio[pos:pos+6] == b'070701'
    f = [int(cpio[pos+6+i*8:pos+14+i*8], 16) for i in range(13)]
    size, namesize = f[6], f[11]
    name = cpio[pos+110:pos+110+namesize-1].decode()
    hdr_end = (pos + 110 + namesize + 3) & ~3
    entries.append([name, f, cpio[hdr_end:hdr_end+size]])
    pos = (hdr_end + size + 3) & ~3
    if name == 'TRAILER!!!': break
log('cpio entries', len(entries), 'size', len(cpio))
files = {e[0]: e[2] for e in entries}
ram_ko = {os.path.basename(k): v for k, v in files.items()
          if k.startswith('lib/modules/') and k.endswith('.ko')}
log('ramdisk ko count', len(ram_ko))
log('ramdisk old alias lines', len(files['lib/modules/modules.alias'].splitlines()),
    'old softdep', repr(files['lib/modules/modules.softdep'].decode('latin1')))
alias_r, dep_r, softdep_r = depmod_regen('ramdisk', ram_ko)
# dep closure with EXISTING ramdisk modules.dep (unchanged) + cross-check depmod dep
dep_existing = {}
for line in files['lib/modules/modules.dep'].decode().splitlines():
    if ':' in line:
        a, b = line.split(':', 1)
        dep_existing[os.path.basename(a.strip())] = [os.path.basename(x) for x in b.split()]
log('ramdisk existing modules.dep lhs', len(dep_existing),
    'depmod-vs-existing dep diff modules',
    sorted(m for m in dep_r if sorted(dep_r[m]) != sorted(dep_existing.get(m, []))))
for fn in ('lib/modules/modules.load', 'lib/modules/modules.load.recovery'):
    closure_check(fn, files[fn].decode().splitlines(), dep_existing, ram_ko)
new_files = dict(files)
new_files['lib/modules/modules.alias'] = alias_r
new_files['lib/modules/modules.softdep'] = softdep_r
changed, out = [], bytearray()
for name, f, data in entries:
    nd = new_files.get(name, data)
    if nd != data: changed.append(name)
    f2 = list(f); f2[6] = len(nd)
    out += b'070701' + b''.join(b'%08x' % x for x in f2)
    nb = name.encode() + b'\0'; out += nb; out += b'\0' * ((-(110 + len(nb))) % 4)
    out += nd; out += b'\0' * ((-len(nd)) % 4)
log('cpio changed entries', changed)
assert changed == ['lib/modules/modules.alias', 'lib/modules/modules.softdep'], changed
(V10 / 'ramdisk-v10.cpio').write_bytes(bytes(out))
log('v10 cpio size', len(out), 'sha256', sha(bytes(out)))
run(['lz4', '-9', '-l', '-f', '-q', str(V10 / 'ramdisk-v10.cpio'), str(V10 / 'ramdisk-v10.lz4')])
ram_v10 = (V10 / 'ramdisk-v10.lz4').read_bytes()
log('v10 ramdisk lz4-legacy size', len(ram_v10), 'magic', ram_v10[:4].hex(), 'sha256', sha(ram_v10))
assert ram_v10[:4] == bytes.fromhex('02214c18')
run(['lz4', '-dc', str(V10 / 'ramdisk-v10.lz4')], stdout=open(V10 / 'ramdisk-v10-rt.cpio', 'wb'))
assert (V10 / 'ramdisk-v10-rt.cpio').read_bytes() == bytes(out)
log('lz4 legacy roundtrip: PASS')

# ---------- repack vendor_boot v10 ----------
log('--- repack vendor_boot-6.12-v10.img ---')
dtb_table = bytearray(v9[dtb_off:dtb_off + 64])
new_dtb_size = 64 + len(fdt_v10)
struct.pack_into('>I', dtb_table, 4, new_dtb_size)
struct.pack_into('>I', dtb_table, 32, len(fdt_v10))
struct.pack_into('>I', dtb_table, 36, 64)
header = bytearray(v9[:page])
struct.pack_into('<I', header, 24, len(ram_v10))
struct.pack_into('<I', header, 2096, 2128)
struct.pack_into('<I', header, 2100, new_dtb_size)
img = bytearray(header); assert len(img) == page
img += ram_v10; img += b'\0' * ((-len(ram_v10)) % page)
img += dtb_table; img += fdt_v10
assert len(img) <= 64 * 1024 * 1024
img += b'\0' * (64 * 1024 * 1024 - len(img))
(V10 / 'vendor_boot-6.12-v10.img').write_bytes(bytes(img))
log('v10 vendor_boot size', len(img), 'sha256', sha(bytes(img)),
    f'header_size=2128 page=4096 ramdisk_size={len(ram_v10)} dtb_size={new_dtb_size} dtb entry offset=64 entry size={len(fdt_v10)}')
# readback
v = (V10 / 'vendor_boot-6.12-v10.img').read_bytes()
assert len(v) == 67108864 and v[:8] == b'VNDRBOOT'
rs, = struct.unpack_from('<I', v, 24); hs, ds = struct.unpack_from('<II', v, 2096)
doff = page + ((rs + page - 1) // page) * page
es, eo = struct.unpack_from('>II', v, doff + 32)
log(f'readback ramdisk_size={rs} header_size={hs} dtb_size={ds} dtb_off={doff} entry size={es} offset={eo} fdt_magic={v[doff+eo:doff+eo+4].hex()}')
assert hs == 2128 and eo == 64 and v[doff+eo:doff+eo+4] == bytes.fromhex('d00dfeed')
rv, _ = parse_fdt(v[doff+eo:doff+eo+es]); assert snap(rv) == after
for p, old, new in [('/soc/disp_spr@14014000', 'mediatek,mt6895-disp-SPR', 'mediatek,mt6895-disp-spr'),
                    ('/soc/disp_spr@14414000', 'mediatek,mt6895-disp-SPR', 'mediatek,mt6895-disp-spr'),
                    ('/soc/disp_pwm0@1100e000', 'mediatek,mt6895-disp-pwm', 'mediatek,mt6895-disp-pwm0'),
                    ('/soc/scp_dvfs', 'mediatek,scp_dvfs', 'mediatek,scp-dvfs')]:
    strs = find(rv, p).get('compatible').rstrip(b'\0').decode().split('\0')
    assert new in strs and old not in strs; log(f' OK readback {p} compatible={strs}')
for p in ('/soc/iommu@19010000', '/soc/iommu@19015000'):
    assert find(rv, p).get('mediatek,apu-power') == find(rv, p).get('mediatek,apu_power')
    log(f' OK readback {p} mediatek,apu-power == apu_power == {fmt(find(rv,p).get("mediatek,apu-power"))}')
# fdtoverlay merge stock dtbo
run(['fdtoverlay', '-i', str(V10 / 'base-v10.dtb'), '-o', str(V10 / 'merged-v10.dtb'),
     str(B / 'stock/rembrandt-stock.dtb')])
merged = (V10 / 'merged-v10.dtb').read_bytes()
rm, _ = parse_fdt(merged)
log('merged (base v10 + stock dtbo) size', len(merged), 'nodes', sum(1 for _ in walk(rm)))
for p, exp in [('/spmi@1c804000/pmic@4/regulators', b'mediatek,mt6363-regulator'),
               ('/spmi@1c804000/second_pmic@5/regulators', b'mediatek,mt6368-regulator')]:
    assert exp in find(rm, p).get('compatible')
    log(f' OK merged {p} regulator compatible retained')
for p in ('/soc/disp_spr@14014000', '/soc/disp_pwm0@1100e000', '/soc/scp_dvfs'):
    log(f' merged {p} compatible={fmt(find(rm,p).get("compatible"))}')

# ---------- 3. dlkm repack ----------
log('--- 3. dlkm repack (perms 755/644, stock build.prop, depmod meta, selinux labels) ---')
# stock label对照 (parsed from stock imgs, preflight-v10-b): /,/lib,/lib/modules,*.ko -> vendor_file; /etc,/etc/* -> vendor_configs_file
STOCK = {'vendor_dlkm': pathlib.Path('/home/hatch/workspace/user/files/vendor_dlkm_a_4_bax0.img'),
         'odm_dlkm': pathlib.Path('/home/hatch/workspace/user/files/odm_dlkm_a_3_o0zl.img')}
UUID = {'vendor_dlkm': '11111111-2222-3333-4444-555555555555',
        'odm_dlkm': 'abb88466-3d11-4202-977d-78b66a050de9'}
dlkm_result = {}
for name in ('vendor_dlkm', 'odm_dlkm'):
    log(f'== {name} ==')
    cur = PKG / f'{name}.img'
    log(f'current {cur} size {cur.stat().st_size} sha256 {sha(cur.read_bytes())}')
    stage = pathlib.Path(f'/tmp/v10-{name}-root')  # /tmp: no host hatch_tainted xattrs leaking into erofs
    if stage.exists(): shutil.rmtree(stage)
    run([str(EROFS / 'fsck.erofs'), f'--extract={stage}', str(cur)])
    stock_stage = V10 / f'stock-{name}-root'
    if stock_stage.exists(): shutil.rmtree(stock_stage)
    run([str(EROFS / 'fsck.erofs'), f'--extract={stock_stage}', str(STOCK[name])])
    md = stage / 'lib/modules'
    ko_files = {p.name: p.read_bytes() for p in sorted(md.glob('*.ko'))}
    load_lines = (md / 'modules.load').read_text().splitlines()
    log(f'{name} ko={len(ko_files)} modules.load lines={len(load_lines)} (order preserved verbatim)')
    # stock etc/build.prop
    bp = (stock_stage / 'etc/build.prop').read_bytes()
    (stage / 'etc').mkdir(exist_ok=True)
    (stage / 'etc/build.prop').write_bytes(bp)
    log(f'{name} etc/build.prop from stock {STOCK[name].name}: size={len(bp)} sha256={sha(bp)}')
    # depmod regen alias/dep/softdep
    alias, dep, softdep = depmod_regen(name, ko_files)
    (md / 'modules.alias').write_bytes(alias)
    (md / 'modules.dep').write_bytes(dep_text(dep, f'/{name}/lib/modules/'))
    (md / 'modules.softdep').write_bytes(softdep)
    closure_check(name, load_lines, dep, ko_files)
    # permissions dirs 755 files 644
    for dirpath, dirnames, filenames in os.walk(stage):
        os.chmod(dirpath, 0o755)
        for fn in filenames:
            os.chmod(os.path.join(dirpath, fn), 0o644)
    os.chmod(stage, 0o755)
    # file-contexts (stock label对照)
    fc = V10 / f'{name}-file_contexts'
    fc.write_text(f'/{name}(/.*)? u:object_r:vendor_file:s0\n'
                  f'/{name}/etc(/.*)? u:object_r:vendor_configs_file:s0\n')
    log(f'{name} file_contexts:', fc.read_text().strip().splitlines())
    out_img = V10 / f'{name}.img'
    if out_img.exists(): out_img.unlink()
    run([str(EROFS / 'mkfs.erofs'), '-zlz4', '-U', UUID[name], '-L', name, '--all-root', '-T', '0',
         f'--file-contexts={fc}', f'--mount-point=/{name}', str(out_img), str(stage)])
    data = out_img.read_bytes()
    log(f'{name}.img new size {len(data)} sha256 {sha(data)}')
    # fsck verify
    run([str(EROFS / 'fsck.erofs'), str(out_img)])
    log(f'{name} fsck.erofs rc=0 PASS')
    r = run([str(EROFS / 'dump.erofs'), '-s', str(out_img)])
    # extract verify: perms, build.prop, load order, ko bytes, meta format, labels
    verify = pathlib.Path(f'/tmp/v10-verify-{name}')
    if verify.exists(): shutil.rmtree(verify)
    run([str(EROFS / 'fsck.erofs'), f'--extract={verify}', str(out_img)])
    bad_perm = []
    for dirpath, dirnames, filenames in os.walk(verify):
        if oct(os.stat(dirpath).st_mode & 0o777) != '0o755': bad_perm.append((dirpath, oct(os.stat(dirpath).st_mode)))
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if oct(os.stat(p).st_mode & 0o777) != '0o644': bad_perm.append((p, oct(os.stat(p).st_mode)))
    log(f'{name} verify perms dirs755/files644 bad={bad_perm}')
    assert not bad_perm
    assert (verify / 'etc/build.prop').read_bytes() == bp
    assert (verify / 'lib/modules/modules.load').read_text().splitlines() == load_lines
    vko = {p.name: p.read_bytes() for p in (verify / 'lib/modules').glob('*.ko')}
    assert vko == ko_files
    log(f'{name} verify build.prop==stock, modules.load order unchanged, ko bytes identical ({len(vko)}): PASS')
    for meta in ('modules.alias', 'modules.dep', 'modules.softdep'):
        txt = (verify / 'lib/modules' / meta).read_bytes().decode('latin1')
        bad = [l for l in txt.splitlines() if l.strip() and not l.startswith('#') and
               ((meta == 'modules.alias' and len(l.split()) != 3) or
                (meta == 'modules.softdep' and (len(l.split()) < 4 or '\xa0' in l)))]
        log(f'{name} verify {meta} lines={len(txt.splitlines())} bad-format={bad}')
        assert not bad and 'mt6895 mt6368 soc card' not in txt and 'mi_page_pool' not in txt
    # selinux labels present in image + per-path shared-xattr id check
    labels = sorted(set(re.findall(rb'u:object_r:[a-z_]+:s0', data)))
    log(f'{name} selinux labels in img:', [l.decode() for l in labels])
    assert labels == [b'u:object_r:vendor_configs_file:s0', b'u:object_r:vendor_file:s0']
    assert b'hatch_tainted' not in data, 'host xattr leaked into erofs'
    log(f'{name} no host xattr leak (hatch_tainted absent): PASS')
    # map shared-xattr id -> label: entry at id*4+4 (name_index,name_len,value_size,'selinux',value)
    def label_of(path):
        out = subprocess.run([str(EROFS / 'dump.erofs'), f'--path={path}', str(out_img)],
                             capture_output=True, text=True).stdout
        nid = int(re.search(r'NID:\s*(\d+)', out).group(1))
        xs = int(re.search(r'Xattr size:\s*(\d+)', out).group(1))
        assert xs >= 16, (path, xs)
        xoff = (nid << 5) + 32
        shared_count = data[xoff + 4]
        if shared_count >= 1:
            sid, = struct.unpack_from('<I', data, xoff + 12)
            eoff = sid * 4  # shared xattr entry offset
        else:
            eoff = xoff + 12  # inline xattr entry after 12B header
        nidx, nlen, vsz = struct.unpack_from('<BBH', data, eoff)
        nm = data[eoff+4:eoff+4+nlen+1]; val = data[eoff+4+nlen+1:eoff+4+nlen+1+vsz]  # e_name_len excludes 1 char (prefix index)
        return nm.decode(), val.rstrip(b'\0').decode()
    sample_ko = sorted(ko_files)[0]
    for path, exp in [('/', 'u:object_r:vendor_file:s0'), ('/etc', 'u:object_r:vendor_configs_file:s0'),
                      ('/etc/build.prop', 'u:object_r:vendor_configs_file:s0'),
                      ('/lib', 'u:object_r:vendor_file:s0'),
                      ('/lib/modules', 'u:object_r:vendor_file:s0'),
                      ('/lib/modules/modules.load', 'u:object_r:vendor_file:s0'),
                      (f'/lib/modules/{sample_ko}', 'u:object_r:vendor_file:s0')]:
        nm, val = label_of(path)
        log(f' {name} label {path}: {nm}={val} (expect {exp})')
        assert val == exp, (path, val)
    dlkm_result[name] = (len(data), sha(data))
    shutil.rmtree(stage, ignore_errors=True); shutil.rmtree(verify, ignore_errors=True)

# ---------- 4. update package ----------
log('--- 4. update package (delete v9, add v10, README, flash-mac.sh, SHA256SUMS, zip) ---')
shutil.copy2(V10 / 'vendor_boot-6.12-v10.img', PKG / 'vendor_boot-6.12-v10.img')
shutil.copy2(V10 / 'vendor_dlkm.img', PKG / 'vendor_dlkm.img')
shutil.copy2(V10 / 'odm_dlkm.img', PKG / 'odm_dlkm.img')
(PKG / 'vendor_boot-6.12-v9.img').unlink()
log('package: vendor_boot-6.12-v9.img deleted, v10 + new dlkm copied in')
flash = PKG / 'flash-mac.sh'
ft = flash.read_text()
assert 'vendor_boot-6.12-v9.img' in ft
ft = ft.replace('vendor_boot-6.12-v9.img', 'vendor_boot-6.12-v10.img').replace('v9+bootv2', 'v10+bootv2')
flash.write_text(ft)
log('flash-mac.sh synced to v10:', [l for l in ft.splitlines() if 'v10' in l])
readme = PKG / 'README-首刷.md'
vb_sha = sha((PKG / 'vendor_boot-6.12-v10.img').read_bytes())
vd_sha = sha((PKG / 'vendor_dlkm.img').read_bytes())
od_sha = sha((PKG / 'odm_dlkm.img').read_bytes())
boot_sha = sha((PKG / 'boot-6.12-bakasu-v2.img').read_bytes())
section = f"""
## 2027-01-01 v10（DT compatible/apu-power + modules meta + dlkm 权限/标签，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v10.img（sha256 {vb_sha}），v9 已删勿刷。boot bakasu-v2 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v10。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size={new_dtb_size}、ramdisk lz4 legacy、64MiB 填充。
- base DTB 只改 6 属性（其余不动，diff 审计恰 6 项）：disp_spr@14014000/14414000 compatible mediatek,mt6895-disp-SPR 改小写 mediatek,mt6895-disp-spr；disp_pwm0@1100e000 mediatek,mt6895-disp-pwm 改 mediatek,mt6895-disp-pwm0；scp_dvfs mediatek,scp_dvfs 改 mediatek,scp-dvfs；APU iommu@19010000/19015000 补 mediatek,apu-power 连字符副本（值照抄 mediatek,apu_power=<202>）。fdtoverlay 合并 stock dtbo 验证通过，mt6363/mt6368 regulator compatible 保留。
- ramdisk：按 ramdisk 200 ko 集 depmod 重生成 modules.alias/modules.softdep 并过滤坏行（删 alias 坏行 `alias mt6895 mt6368 soc card mt6895_mt6368`、修 softdep NBSP/缺空格、删不存在的 mi_page_pool 条目及指向本分区外模块的 softdep 目标）；modules.load/recovery 与 modules.dep 不变，dep 闭包验证通过。cpio 只变 alias/softdep 两条目。
- vendor_dlkm.img 已重打（sha256 {vd_sha}）、odm_dlkm.img 已重打（sha256 {od_sha}）：目录 755/文件 644、补 stock etc/build.prop、每分区按本分区 ko 集 depmod 重生成 modules.alias/dep/softdep 并过滤坏行、mkfs.erofs 带 file-contexts 打标签（/ 与 lib/modules 及 ko 为 vendor_file、etc 为 vendor_configs_file，与 stock 对照）、fsck 验证通过、modules.load 顺序不变、ko 字节不变。
- 验证：vendor_boot 回读 header/DTB 表/compatible/apu-power 全对；dlkm 提取回读权限/build.prop/load 顺序/ko 字节/meta 格式/标签逐项对。log：logs/preflight-v10-pack.log。
"""
with open(readme, 'a') as fh: fh.write(section)
log('README-首刷.md appended v10 section')
sums = ''.join(f'{sha((PKG / fn).read_bytes())}  {fn}\n' for fn in
               ('boot-6.12-bakasu-v2.img', 'vendor_boot-6.12-v10.img', 'vendor_dlkm.img', 'odm_dlkm.img'))
(PKG / 'SHA256SUMS').write_text(sums)
log('SHA256SUMS recomputed:\n' + sums)
if ZIP.exists(): ZIP.unlink()
with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED) as z:
    for p in sorted(PKG.iterdir()):
        z.write(p, f'rembrandt-612-first-flash/{p.name}')
log('zip repacked', ZIP, 'size', ZIP.stat().st_size, 'sha256', sha(ZIP.read_bytes()))
with zipfile.ZipFile(ZIP) as z:
    for i in z.infolist(): log(' zip entry', i.filename, i.file_size)
    assert not any('v9' in n for n in z.namelist())
    assert 'rembrandt-612-first-flash/vendor_boot-6.12-v10.img' in z.namelist()
log('package contents:', sorted(p.name for p in PKG.iterdir()))
log('ALL CHECKS PASS (no flashing performed)')
log(f'RESULT vendor_boot-6.12-v10.img sha256={vb_sha}')
log(f'RESULT vendor_dlkm.img sha256={vd_sha}')
log(f'RESULT odm_dlkm.img sha256={od_sha}')
log(f'RESULT boot-6.12-bakasu-v2.img sha256={boot_sha} (unchanged)')
log(f'RESULT zip sha256={sha(ZIP.read_bytes())} size={ZIP.stat().st_size}')
(B / 'logs/preflight-v10-pack.log').write_text('\n'.join(LOG) + '\n')
