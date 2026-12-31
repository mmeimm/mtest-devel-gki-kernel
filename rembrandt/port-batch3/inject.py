import pathlib
root = pathlib.Path("kernel_device_modules-6.12")
panel = "drivers/gpu/drm/panel"
new_panel = [panel + ":panel-m11r-38-0a-0a-dsc-cmd",
             panel + ":mediatek-drm-gateic",
             panel + ":mediatek-drm-panel-drv"]
touch = "drivers/input/touchscreen/GT9886"
new_touch = [touch + ":fts_touch_spi", touch + ":xiaomi_touch"]
allow = root / "kernel/kleaf/x6871_modules.bzl"
lines = allow.read_text().splitlines(keepends=True)
kept = [l for l in lines if "panel:panel-rm69220-vdo-x6871" not in l]
print("allowlist dropped:", len(lines) - len(kept))
assert len(lines) - len(kept) == 1
text = "".join(kept)
add = "".join('    "//kernel_device_modules-{}/%s".format(kernel_version): True,\n' % x
              for x in new_panel + new_touch if x not in text)
assert text.rstrip().endswith("}")
allow.write_text(text.rstrip()[:-1] + add + "}\n")
mgk = root / "kernel/kleaf/mgk_64.bzl"
m = mgk.read_text()
anchor = '"//kernel_device_modules-{}/drivers/gpu/drm/panel:panel-rm69220-vdo-x6871".format(kernel_version),'
assert anchor in m and "panel-m11r" not in m
addm = "".join('\n    "//kernel_device_modules-{}/%s".format(kernel_version),' % x for x in new_panel)
m = m.replace(anchor, anchor + addm, 1)
anchor = '"//kernel_device_modules-{}/drivers/input/touchscreen/GT9886:gt9886".format(kernel_version),'
assert anchor in m and "fts_touch_spi" not in m
addm = "".join('\n    "//kernel_device_modules-{}/%s".format(kernel_version),' % x for x in new_touch)
mgk.write_text(m.replace(anchor, anchor + addm, 1))
kc = root / "drivers/gpu/drm/panel/Kconfig"
k = kc.read_text()
assert "DRM_PANEL_M11R_38_0A_0A_DSC_CMD" not in k
anchor = "config DRM_MEDIATEK_PANEL\n"
assert anchor in k
entry = ("config DRM_PANEL_M11R_38_0A_0A_DSC_CMD\n"
         "\ttristate \"M11R 38 0A 0A DSC cmd mode panel\"\n"
         "\tdepends on OF\n\tdepends on DRM_MIPI_DSI\n"
         "\tdepends on BACKLIGHT_CLASS_DEVICE\n\thelp\n"
         "\t  M11R DSC cmd mode OLED panel (Redmi K60E rembrandt).\n\n")
kc.write_text(k.replace(anchor, entry + anchor, 1))
build = root / "drivers/gpu/drm/panel/BUILD.bazel"
b = build.read_text()
assert "panel-m11r" not in b
b += open("/tmp/panel-build-append.txt").read() if False else ""
panel_append = [
'',
'# rembrandt port batch 3 (panel group)',
'define_mgk_ddk_ko(',
'    name = "panel-m11r-38-0a-0a-dsc-cmd",',
'    srcs = ["panel-m11r-38-0a-0a-dsc-cmd.c"],',
'    header_deps = [',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:ddk_public_headers".format(kernel_version),',
'    ],',
'    hdrs = glob(["**/*.h"]),',
'    includes = ["."],',
'    copts = [',
'        "-I$(DEVICE_MODULES_PATH)/drivers/misc/mediatek/include/mt-plat",',
'    ],',
'    ko_deps = [',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:mtk_panel_ext".format(kernel_version),',
'    ],',
')',
'define_mgk_ddk_ko(',
'    name = "mediatek-drm-gateic",',
'    srcs = [',
'        "mtk_drm_panel_i2c.c",',
'        "mtk_drm_gateic_rt4801h.c",',
'        "mtk_drm_gateic_rt4831a.c",',
'        "mtk_drm_gateic.c",',
'    ],',
'    header_deps = [',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:ddk_public_headers".format(kernel_version),',
'    ],',
'    hdrs = glob(["**/*.h"]),',
'    includes = ["."],',
'    ko_deps = [',
'        "//kernel_device_modules-{}/drivers/leds:leds-mtk".format(kernel_version),',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2/v1:mediatek_drm_v1".format(kernel_version),',
'    ],',
'    copts = [',
'        "-I$(DEVICE_MODULES_PATH)/drivers/leds",',
'        "-I$(DEVICE_MODULES_PATH)/include",',
'        "-I$(DEVICE_MODULES_PATH)/drivers/misc/mediatek/include/mt-plat",',
'    ],',
')',
'define_mgk_ddk_ko(',
'    name = "mediatek-drm-panel-drv",',
'    srcs = [',
'        "mtk_round_corner/mtk_drm_rc.c",',
'        "mtk_drm_panel_helper.c",',
'        "mtk_drm_panel_helper_dbi.c",',
'        "mtk_drm_panel_helper_dpi.c",',
'        "mtk_drm_panel_helper_dsi.c",',
'        "mtk_drm_panel_drv_dbi.c",',
'        "mtk_drm_panel_drv_dpi.c",',
'        "mtk_drm_panel_drv_dsi.c",',
'        "mtk_drm_panel_drv.c",',
'    ],',
'    header_deps = [',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:ddk_public_headers".format(kernel_version),',
'    ],',
'    hdrs = glob(["**/*.h"]),',
'    includes = ["."],',
'    ko_deps = [',
'        ":mediatek-drm-gateic",',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:mtk_panel_ext".format(kernel_version),',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2/v1:mediatek_drm_v1".format(kernel_version),',
'    ],',
'    copts = [',
'        "-I$(DEVICE_MODULES_PATH)/drivers/leds",',
'        "-I$(DEVICE_MODULES_PATH)/include",',
'        "-I$(DEVICE_MODULES_PATH)/drivers/misc/mediatek/include/mt-plat",',
'    ],',
')',
'']
build.write_text(b + "\n".join(panel_append))
tb = root / "drivers/input/touchscreen/GT9886/BUILD.bazel"
b = tb.read_text()
assert "fts_touch_spi" not in b
touch_append = [
'',
'# rembrandt port batch 3 (touch group, sources in rembrandt/)',
'define_mgk_ddk_ko(',
'    name = "xiaomi_touch",',
'    srcs = ["rembrandt/xiaomi_touch.c"],',
'    hdrs = ["rembrandt/xiaomi_touch.h"],',
'    includes = ["rembrandt"],',
')',
'define_mgk_ddk_ko(',
'    name = "fts_touch_spi",',
'    srcs = [',
'        "rembrandt/fts/fts_lib/ftsCompensation.c",',
'        "rembrandt/fts/fts_lib/ftsCore.c",',
'        "rembrandt/fts/fts_lib/ftsError.c",',
'        "rembrandt/fts/fts_lib/ftsFrame.c",',
'        "rembrandt/fts/fts_lib/ftsIO.c",',
'        "rembrandt/fts/fts_lib/ftsTest.c",',
'        "rembrandt/fts/fts_lib/ftsTool.c",',
'        "rembrandt/fts/fts_lib/ftsFlash.c",',
'        "rembrandt/fts/fts_lib/ftsGesture.c",',
'        "rembrandt/fts/fts_proc.c",',
'        "rembrandt/fts/fts.c",',
'    ],',
'    hdrs = glob(["rembrandt/fts/**/*.h"]) + ["rembrandt/xiaomi_touch.h"],',
'    includes = ["rembrandt/fts", "rembrandt"],',
'    copts = [',
'        "-I$(DEVICE_MODULES_PATH)/drivers/gpu/drm/mediatek/mediatek_v2/",',
'    ],',
'    ko_deps = [',
'        ":xiaomi_touch",',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:mtk_disp_notify".format(kernel_version),',
'        "//kernel_device_modules-{}/drivers/spi:spi-mt65xx".format(kernel_version),',
'    ],',
'    header_deps = [',
'        "//kernel_device_modules-{}/drivers/gpu/drm/mediatek/mediatek_v2:ddk_public_headers".format(kernel_version),',
'    ],',
')',
'']
tb.write_text(b + "\n".join(touch_append))
print("v6 patches applied")
