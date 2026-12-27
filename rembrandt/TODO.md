# rembrandt 板级适配 TODO（CI 入口预留）

2026-12-27 更新：baseline run #7 成功（553 .ko/唯一名 420，vermagic
6.12.92-android16-6，见 baseline-vs-stock.md）。`mode=rembrandt` 已落地
v1：workflow 注入 rembrandt.config（仅 stock 确认的 et7480，X6871 专有
Transsion 项全关）并以 OVERLAYS="entry_level_legacy.config rembrandt.config"
构建（build.sh 原生支持 OVERLAYS，无需 patch/ fork 先行）。板级驱动 port
（39 个 stock 独有 .ko）未完成前产物不可刷机。
run #8（52096908433，rembrandt v1）Build 失败：关 CONFIG_TC_CLASS_SUPPORT
后 tc_common_class.h 的 static-inline stub 与 tc_common_class.c 重定义
（8 处）。根源：kernel/kleaf/x6871_modules.bzl allowlist 无条件构建
tc_*/fs1599 等 Transsion 目标，mtk_battery 还 ko_deps tc_common_class，
config 关不掉。v2 已恢复三个 =m（TC_CLASS_SUPPORT/TC_CHARGER/
SND_SOC_FS1599），只关 X6871 的 =y 功能开关；Transsion .ko 在 rembrandt
无 DT 节点不会 bind，真正裁剪要 fork/patch allowlist（连同 ko_deps）。
run #9（52103144201，rembrandt v2）Build 失败：关
TRANSSION_DOZE_BRIGHTNESS_SUPPORT 后，无条件构建的
panel-rm69220-vdo-x6871.c:90 `last_aod_level` 无人使用，
-Werror=unused-variable（已跑到 5288/5358 actions，其余关掉的 =y 开关
未见同类错误）。v3 不恢复该功能开关，改为 workflow 在 sync 后 patch
注入：该变量加 `__maybe_unused` 并 grep 校验（patch 注入机制就此建立，
后续板级 port 也走这条路，直到 fork 模块仓）。

## 适配清单（来自 ../notes/diff-table.md）

1. **模块仓 fork**：fork `ramabondanp/alps-kernel_device_modules` 与
   `alps-vendor_mediatek_kernel_modules`，开 `rembrandt-android16-6.12` 分支；
   workflow 的 local_manifest 改指向 fork（当前用 manifest 仓钉版
   `2caefd9` 的 local_manifest.xml，revision 为 `x6871-android16-6.12`）。
2. **config fragment**：新增 `rembrandt.config` 替代 `X6871.config`，
   workflow env `DEFCONFIG_OVERLAYS` 改为
   `entry_level_legacy.config rembrandt.config`，并 patch build.sh 读取该变量
   （上游 build.sh 把 overlays 写死在脚本里）。
3. **DTS**：rembrandt.dts + cust.dtsi（DrvGen 生成物，需用 stock dtbo overlay
   + vendor_boot base DTB 重建）放入模块树
   `kernel_device_modules-6.12/arch/arm64/boot/dts/mediatek/`，
   workflow env `REMBRANDT_DTS_PATH` 已预留。注意 rembrandt stock DT 是
   5.10 时代节点，与 6.12 模块 DT 期望的差异是最大风险。
4. **板级驱动 port**（从 ProjectRembrandt 5.10.245 树）：
   面板 M11R_38/K6895V1、ST FTS V521 触控、SC8551、bq28z610、
   IMX582/IMX596/GC02M1、Goodix/FPC 指纹、tcs3701/akm09919/lsm6dso。
5. **删除 X6871 独有**：panel-rm69220、Pixelworks Iris、AW22xxx、
   tran_* 框架、x6871_cam_cal。
6. **打包**：vendor_boot/vendor_dlkm/odm_dlkm 按 rembrandt 分区表 repack
   （EROFS + AVB），boot/system_dlkm 用 Google 官方
   `android16-6.12-2026-09_r16` 的 boot-lz4.img + system_dlkm.erofs.img；
   dtbo 是否保留 stock 取决于 DT 审计结论。
7. **KMI 全量检查**：repack 后跑 manifest 仓
   `tools/verify-kmi-abi.py --kver 6.12` 8 道门（workflow 里已留注释位置）。
8. **HyperOS 4 兼容**：目标用户态为官改 HyperOS 4，HAL 私有 ioctl /
   SELinux 节点需逐项对照 stock 镜像（boot/vendor_boot/dtbo 已部分到手，
   vendor_dlkm/odm_dlkm/vbmeta 待补）。

## run #10 结果（2026-12-27）
- run 52109925972（rembrandt/user v3）completed success：
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52109925972
- Collect 553 个 .ko（ko-list 553 行），vermagic 全量一致
  `6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`。
- artifact rembrandt-6.12-rembrandt-user-10（257,285,032 bytes，
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52109925972/artifacts/17977489383 ，
  2027-01-10 过期），内含 rembrandt-6.12-modules-rembrandt-user.tar.gz。
- 原始 log：logs/run10/。已按要求发通知邮件到 carewfs@qq.com（该 run 一次）。
- 仍不可刷机：板级驱动 port、cust.dtsi 重建、repack/AVB、KMI 全量、
  HyperOS 4 HAL/SELinux 对照未完成；刷机前等 Tian 确认。
