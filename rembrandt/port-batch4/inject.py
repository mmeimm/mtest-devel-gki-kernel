import pathlib, re, sys
root = pathlib.Path("kernel_device_modules-6.12")
new = ["drivers/dma-buf/heaps:mtk_mm_heap",
       "drivers/mmc/host:mtk-mmc-autok"]
allow = root / "kernel/kleaf/x6871_modules.bzl"
text = allow.read_text()
add = "".join('    "//kernel_device_modules-{}/%s".format(kernel_version): True,\n' % x
              for x in new if x not in text)
assert text.rstrip().endswith("}")
allow.write_text(text.rstrip()[:-1] + add + "}\n")
print("allowlist appended batch4:", add.count("True"))
mgk = root / "kernel/kleaf/mgk_64.bzl"
m = mgk.read_text()
for target, anchor_name in [(new[0], "system_heap"), (new[1], "mtk-mmc")]:
    if target in m:
        continue
    pat = re.compile(r'([ \t]*"//kernel_device_modules-\{\}/[^"]*:' + anchor_name +
                     r'"\.format\(kernel_version\),)')
    mm = pat.search(m)
    assert mm, anchor_name
    m = m[:mm.end()] + ('\n    "//kernel_device_modules-{}/%s".format(kernel_version),' % target) + m[mm.end():]
mgk.write_text(m)
print("mgk_64.bzl batch4 inserted")
for d in ["drivers/dma-buf/heaps", "drivers/mmc/host"]:
    p = root / d
    print(d, sorted(x.name for x in p.iterdir())[:60])
hb = root / "drivers/dma-buf/heaps/BUILD.bazel"
b = hb.read_text()
if "mtk_mm_heap" not in b:
    b += '''
# rembrandt port batch 4
define_mgk_ddk_ko(
    name = "mtk_mm_heap",
    srcs = ["mtk_mm_heap.c"],
    hdrs = glob(["**/*.h"]),
    includes = ["."],
    copts = [
        "-I$(DEVICE_MODULES_PATH)/drivers/misc/mediatek/include/mt-plat",
        "-I$(DEVICE_MODULES_PATH)/include",
    ],
)
'''
    hb.write_text(b)
mb = root / "drivers/mmc/host/BUILD.bazel"
b = mb.read_text()
if "mtk-mmc-autok" not in b:
    # clone mtk-mmc target attrs (cqhci.h include path etc, run33)
    i = b.find('name = "mtk-mmc"')
    assert i > 0
    start = b.rfind("define_mgk_ddk_ko(", 0, i)
    depth = 0
    for j in range(start, len(b)):
        if b[j] == "(":
            depth += 1
        elif b[j] == ")":
            depth -= 1
            if depth == 0:
                block = b[start:j + 1]
                break
    print("mtk-mmc block:\n", block)
    block = block.replace('name = "mtk-mmc"', 'name = "mtk-mmc-autok"', 1)
    block = re.sub(r'srcs = \[[^\]]*\]', 'srcs = ["mtk-mmc-autok.c"]', block, count=1, flags=re.S)
    block = block.replace('"mtk-mmc.h",', '"mtk-mmc.h",\n\t\t"mtk-mmc-autok.h",', 1)
    mb.write_text(b + "\n# rembrandt port batch 4\n" + block + "\n")
print("batch4 BUILD targets appended")
