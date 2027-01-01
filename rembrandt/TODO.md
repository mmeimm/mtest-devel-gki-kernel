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

## run #11 结果（2026-12-31，板级 port 第一批 v4）
- 39 个 stock-only 分类见 notes/stock-only-39-classification.md：
  (a) 已有源码+target 14、(b) GKI 核心/等价改名 12、(c) 真缺失 13。
  关键机制：mgk_64.bzl `_filter_x6871_modules()` 按
  x6871_modules.bzl allowlist 过滤，开 CONFIG 不够。
- v4 patch 注入：allowlist 追加 14 target（MTK 充电栈 10 +
  extcon-mtk-usb + pidmap + fan53870-ldo + wl2868c-regulator），
  mgk 表补 charger_class，两 regulator platform 加 mt6895，
  rembrandt.config 开 MTK_CHARGER 等 7 个 CONFIG。
- run 52934286920（rembrandt/user）completed success：
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52934286920
  `Build completed successfully, 5458 total actions`，
  `collected ko_count=567`（553+14），unique 567，vermagic 全量
  `567 6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`。
- artifact rembrandt-6.12-rembrandt-user-11（260,343,831 bytes，
  id 18320105599，2027-01-14 过期）。原始 log logs/run11/。
- stock-only 按名剩 19：(c) 13 + fan53870/wl2868c 改名件
  （-ldo/-regulator 后缀）+ mediatek-drm/mtk-swpm-perf-arm-pmu/
  xhci-mtk-hcd 等价改名 + regmap-spmi（核心侧待打包核对）。
  cfg80211/mac80211/zram/zsmalloc/reboot-mode 等已在产物内。
- 下一批：摘 tc_* 充电栈（与 charger_class 同符号，mt6375-charger
  需换非 Transsion 源码）+ (c) 类按面板/触控/SC8551/bq28z610 优先
  从 5.10 树 port（panel-m11r 76KB、fts L11_fts_spi 整目录、
  xiaomi_touch 39KB、sc8551 34KB、bq28z610 64KB、pd_cp_manager
  50KB、simtray 2KB）。仍不可刷机，未动手机。

## run #12-#21 结果（2026-12-31，板级 port 第二批 v5）
- 内容：allowlist 摘 Transsion tc_* 充电栈 29 + tran_charge_transfer/
  tran_usb_ctrl/pca_tfcp_ta/tran_extcon_usb（共 33，tran_extcon_usb
  ko_deps tc_tcpc/tc_common_class，run #14 抓到）；CONFIG_TC_CLASS_SUPPORT/
  TC_CHARGER 关；mt6375-charger 换树内非 Transsion 源
  drivers/power/supply/mt6375-charger.c（ko_deps charger_class+
  mtk_chg_type_det）；mtk_battery_manager 去 tc_common_class ko_dep
  （header stub 生效）；charger_class.h/.c 补小米 cp ops+wrappers
  （is_bypass_enabled/cp_set_mode/cp_device_init/cp_get_vbatt/
  cp_get_ibatt/cp_enable_adc/cp_get_bypass_support，ops 字段追加末尾），
  adapter_class 补 set_cap_xm；pmic_voter.c/h 回 mtk_charger_framework
  （5.10 布局）；port simtray/sc8551/bq28z610/pd_cp_manager
  （源码仓内 rembrandt/port-batch2/，workflow raw 拉取注入
  drivers/power/supply/mediatek/，hwid.h stub）。
- 适配要点：i2c/platform remove 改 void、probe 去 id（sc8551 用
  of_device_get_match_data）、driver .owner 删除、bq28z610 time_init
  改名+ktime %lld+night_charging clamp 删除（6.12 mtk_battery 无此字段）、
  sc8551 cp_property 本地定义、pd_cp_manager 小米 usb_property 层本地
  stub（usb_get/set_property/night_charging_get_flag/soft_reset，
  运行时值恒 0/-ENOTSUPP，framework 侧待 port）+ pd_connect_event
  本地枚举+icl_votable 改用自有 find_votable("CHARGER_ICL")。
- 失败迭代：#12 新建 drivers/misc/BUILD.bazel 改 bazel package 边界致
  Kconfig sandbox 丢 drivers/misc/mediatek/Kconfig（simtray 挪入
  power/supply 包）；#13 bq28z610 编译错；#14 tran_extcon_usb 拉回
  tc_common_class redefinition；#15 sc8551 hdrs 缺 adapter_class.h 等；
  #16 sc8551 cp_property/id；#17 modpost chr_get_debug_level undefined
  （sc8551 ko_deps 加 mtk_charger_framework）；#18-#20 pd_cp_manager
  枚举/字段问题。
- run #21（52986201136，rembrandt/user）completed success：
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52986201136
  `INFO: Build completed successfully, 5168 total actions`，
  `allowlist dropped: 33`，`collected ko_count=538`（567-33+4），
  unique 538，vermagic 全量
  `538 6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`。
  tc_*.ko 0 个；simtray/sc8551/bq28z610/pd_cp_manager/mt6375-charger/
  charger_class 均在产物内。depmod 一条既有 warning：
  wlan_drv_gen4m_6895.ko needs unknown symbol update_pre_cal_status
  （与本批无关，baseline 即有待核）。
- artifact rembrandt-6.12-rembrandt-user-21（255,811,434 bytes，
  id 18341041677，2027-01-14 过期）。原始 log logs/run12/…run21/。
- stock-only 按名剩 15：fts_touch_spi、xiaomi_touch、
  panel-m11r-38-0a-0a-dsc-cmd、mediatek-drm-gateic、
  mediatek-drm-panel-drv、gpu_plaid、mi-memory、mtk-mmc-autok、
  mtk_mm_heap（真缺失 9）+ fan53870/wl2868c 改名件 +
  mediatek-drm/mtk-swpm-perf-arm-pmu/xhci-mtk-hcd 等价改名 +
  regmap-spmi（核心侧待打包核对）。
- 下一批：面板+触控（panel-m11r/fts_touch_spi/xiaomi_touch +
  mediatek-drm-gateic/panel-drv target）；pd_cp_manager 的
  usb_property framework 侧 port；仍不可刷机，未动手机。

## run #22-#32 结果（2026-12-31/2027-01-01，板级 port 第三批 v6 面板+触控）
- 内容：panel-m11r-38-0a-0a-dsc-cmd 从 5.10 port（去 mi_disp 整块、
  本地 struct lcm/LCM_setting_table、init 挂 .panel_init、round
  corner 关）；mediatek-drm-gateic/mediatek-drm-panel-drv 树内源码
  新建 BUILD target（ko_deps leds-mtk+mediatek_drm_v1 /
  gateic+mtk_panel_ext+mediatek_drm_v1）；allowlist 摘 X6871
  panel-rm69220；CONFIG_DRM_MEDIATEK_PANEL=m +
  DRM_PANEL_M11R_38_0A_0A_DSC_CMD=m（Kconfig 补符号）。
  fts_touch_spi（L11a 变体，rembrandt.config 确认）+ xiaomi_touch
  从 5.10 port，注入 GT9886 包 rembrandt/ 子目录；fts 显示通知
  mi_disp→mtk_disp_notify，probe -EPROBE_DEFER 等 xiaomi_touch。
  源码仓内 rembrandt/port-batch3/，注入脚本 inject.py（workflow
  表达式长度上限，v6 python 外置）。
- 失败迭代：#22 mtk_log.h aee.h include 路径（补 mt-plat copts）；
  #23 m11r format/prototype/MIPI_DSI_MODE_EOT_PACKET 已删；
  #24 xiaomi_touch no_llseek→noop_llseek；#25 gateic modpost
  mtk_dprec_logger_pr/g_mobile_log/g_detail_log undefined
  （ko_deps 加 mediatek_drm_v1）；#26 fts stdarg.h→linux/stdarg.h；
  #27 spi_transfer delay_usecs→delay.value；#28 vmalloc.h；
  #29 fallthrough 标注+pinctrl/consumer.h+of_get_named_gpio；
  #30/#31 reset-gpio 第二处 of_get_named_gpio_flags。
- run 53043496537（rembrandt/user）completed success：
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/53043496537
  `INFO: Build completed successfully, 5188 total actions`，
  `collected ko_count=542`（538-1 rm69220+5），unique 542，
  vermagic 全量
  `542 6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`。
  panel-m11r/mediatek-drm-gateic/mediatek-drm-panel-drv/
  fts_touch_spi/xiaomi_touch 均在产物内，rm69220 已摘。
- artifact rembrandt-6.12-rembrandt-user-35（258,045,232 bytes，
  id 18365325150，2027-01-14 过期）。原始 log logs/run22/…run32/。
- stock-only 按名剩 10：gpu_plaid、mi-memory、mtk-mmc-autok、
  mtk_mm_heap（真缺失 4）+ fan53870/wl2868c 改名件 +
  mediatek-drm/mtk-swpm-perf-arm-pmu/xhci-mtk-hcd 等价改名 +
  regmap-spmi（核心侧待打包核对）。
- 下一批源码位置已核：mtk_mm_heap 在 5.10
  drivers/dma-buf/heaps/mtk_mm_heap.c；mtk-mmc-autok 在
  drivers/mmc/host/mtk-mmc-autok.c/.h；gpu_plaid/mi-memory
  5.10 树内无同名文件（疑小米私有/改名，待查 stock 符号）。
  功能缺口：mi_disp 特性（DC/GIR/SPR/WP/doze 亮度/ESD/round
  corner）、fts AOD LP 事件无 MTK 等价，实机验证。仍不可刷机。

## run #33-#36 结果（2027-01-01，板级 port 第四批 v7 最后一批真缺失）
- mtk_mm_heap 从 5.10 port 成功（源码仓内 rembrandt/port-batch4/，
  注入 drivers/dma-buf/heaps/，6.12 树已有 page_pool/deferred-free/
  mtk_heap 头文件）。run 53069797752（rembrandt/user）completed success：
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/53069797752
  `INFO: Build completed successfully, 5198 total actions`，
  `allowlist appended batch4: 1`，`collected ko_count=543`（542+1），
  vermagic 全量
  `543 6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`。
  原始 log logs/run33/…run36/。
- mtk-mmc-autok 不单独 port：5.10 版依赖已删的寄存器宏/struct 字段
  （run #35 大量 undeclared），且 6.12 mtk-mmc.c 已内含 tuning
  （autok_simple_score64 等），无 autok_* 外部调用，功能已合并进
  mtk-mmc.ko。stock-only 按名仍列它，属等价合并。
- gpu_plaid / mi-memory 跳过：5.10 树无源码，小米私有。stock .ko
  符号/字符串确认：gpu_plaid 是游戏监测 misc/sysfs 接口
  （compatible xiaomi-gpu-plaid，game_data/game_parameters，
  内置腾讯/米哈游包名），mi-memory 是 UFS/DDR 信息接口
  （depends ufs-mediatek-mod，get_ufs_xiaomi）。均非开机必需，
  缺失只影响小米游戏/存储信息特性，不硬造 stub。
- stock-only 按名剩 9：gpu_plaid、mi-memory、mtk-mmc-autok
  （已合并）+ fan53870/wl2868c 改名件 + mediatek-drm/
  mtk-swpm-perf-arm-pmu/xhci-mtk-hcd 等价改名 + regmap-spmi
  （核心侧待打包核对）。39 个板级驱动至此全部有着落。
- 下一步：cust.dtsi 重建、打包 repack/AVB、KMI 全量、
  HyperOS 4 HAL/SELinux 对照。仍不可刷机，未动手机。

## 设备树+打包（2027-01-01）
- cust.dtsi 重建完成（dt-rebuild/cust.dtsi 62617B），重编 dtbo 与 stock 字节级一致（84 fragments/59 targets，旧记 356 为重复计数）；结论 dtbo 保持 stock blob，重建源码作后续改 DT 基础。ProjectRembrandt 无现成 cust/dts，dtbo 是 proprietary blob。
- DT 审计：panel/fts/sc8551/bq28z610/pd_cp/simtray/et7480 对上；camera imx582/596/gc02m1 + goodix 指纹 6.12 无驱动；tfa9874/NFC 启用未证实。
- 打包产出 out/：boot-lz4.img（官方 android16-6.12-2026-09_r16 ci 16901051）、system_dlkm.erofs.img、vendor_boot-6.12.img（64MiB，ramdisk 200 .ko）、vendor_dlkm.img（407 文件/load 169）、odm_dlkm.img（26）、vbmeta-flags3.img。sha256 见 out/SHA256SUMS，说明 out/README-packaging.md，log logs/packaging.log。
- KMI verify-kmi-abi.py 8/8 PASS（本地等价布局，门1平凡 PASS）；regmap-spmi 核心内置 =y。
- 缺口/刷前必须解决：rembrandt 无 system_dlkm 分区（vendor_dlkm/odm_dlkm 是 super 逻辑分区），system_dlkm 镜像无处刷，需改 super 新建逻辑分区或 single-boot 并入 vendor 侧；需实测 lpdump/by-name。stock vendor_boot 为 Tian 2027-01-01 确认的现版本 dd 提取（prop.default 仍显示 V816.0.12.0.UMMCNXM，系官改包沿用旧 prop，不作版本判据）；仍需 boot/vbmeta/vbmeta_system/vbmeta_vendor/odm_dlkm 原镜像对照。
- HyperOS4 审计 notes/hyperos4-compat-audit.md（含 ProjectRembrandt 补充）：高风险 SELinux/camera/display mi_disp/充电 PD stub（快充状态机不启动）；指纹 UDFPS HBM 依赖 mi_disp。仍不可刷机，未动手机，刷前等 Tian 确认。
- boot_a 实测（2027-01-01 Tian 上传）：5.10.237-android12-9 + SukiSU/SUSFS
  v2.4.0 内置，header v4/os12/gzip kernel/generic ramdisk 在 boot 内，
  single-boot 无 init_boot。打包须重打 boot 带 generic ramdisk（官方
  init_boot ramdisk 优先）、kernel gzip 重压；system_dlkm 解法首选并入
  vendor_dlkm 二阶段。明细 out/README-packaging.md、logs/boot-a-analysis.log。
  仍缺分区列表/vbmeta*/odm_dlkm 原镜像。未刷机。
- repack2（2027-01-01）：boot-6.12.img 产出（官方 6.12 kernel gzip 重压 +
  现机 generic ramdisk 兜底，官方 init_boot 不在 kernel CI 404；18.8MB/64MiB，
  header v4/os12/cmdline 空，sha256 12c46015…）；boot-lz4.img 作废勿刷。
  111 签名模块并入 vendor_dlkm（518 文件/load 280，原序保留、depmod 无
  warning、未解析 0，47.3MB sha256 943d90a6…），system_dlkm.erofs 不再刷。
  KMI 门4/5 复跑 0/0；门7=197 为签名模块合并的预期记账。分区表已核：
  无 system_dlkm/init_boot，boot/vendor_boot 各 64MiB 容量够，super 8.5GiB。
  仍缺 lpdump/mapper 清单（逻辑分区尺寸）、vbmeta*/odm_dlkm 原镜像。
  明细 out/README-packaging.md repack2 节，log logs/repack2.log。未刷机。
- 首刷方案（2027-01-01，基于 Tian lpdump）：super 尾部空闲约
  1.86GiB，vendor_dlkm_a 建议扩 19.46MB->64MiB、odm_dlkm_a
  340KiB->4MiB，fastbootd resize-logical-partition，空间足够。
  virtual AB 当前槽 a，b 槽逻辑分区为空不能切槽回滚；回滚靠
  备份镜像刷回+shrink（19460096/348160）。permissive 变体 boot
  尚未产出（刷前准备项）。仍缺 vbmeta/vbmeta_system/
  vbmeta_vendor/odm_dlkm 原镜像核 chain/rollback/模块清单，
  拿到前不刷。明细 out/README-packaging.md 首刷方案节，
  log logs/first-flash-plan.log。未刷机。
- vbmeta/原镜像核对定稿（2027-01-01）：vbmeta_a 本身 flags=3、rollback=0，
  chain boot/vbmeta_system/vbmeta_vendor，vbmeta 三件套全部不刷
  （vbmeta-flags3.img 作废勿刷）。stock odm_dlkm 0 个 .ko（只有 etc），
  stock vendor_dlkm 223 .ko 含 connectivity 全套、我们已覆盖。
  首刷清单定稿见 out/README-packaging.md，log logs/vbmeta-check.log。
  还差 vendor_boot_a/dtbo_a 备份 + Tian 首刷确认。未刷机。

## v8-v13 本地打包/DT 修改（2027-01-01/02，此前只在本地，现推仓）
- v8：CI run 53138938769 成功，ged 接受 GE_ALLOC 18/22、bq28z610 注册 battery 节点，543 ko；静态再扫无新卡点。
- v9：DT 十六进制误写错值改回、mmqos supply、连字符双胞胎、删一阶段关时钟模块（modules.load 200->198）、mt6368-regulator 前移。vendor_boot v9 sha256 7d756029…f60。
- v10：compatible 名字对不上 4 处修复；dlkm SELinux 标签/权限/build.prop/depmod 重生成。vendor_boot v10 d1fe333d…f1ba0。
- v11：音频 compatible 下划线改连字符 2 处；dsi_te 空格/slbc enable 定案保留。vendor_boot v11 ff1b3b12…8ebbe。
- v12：纯加 30 属性 supply/interrupt-names 双胞胎，删 3 条悬空 softdep。vendor_boot v12 27f630bb…c398。
- v13：外部 AI 五条+四条盲区核完均不成立，v13=v12 逐字节相同改名防刷错。待实机刷抓 pstore（等看门狗自动重启，勿长按电源）。
- 本地材料推仓 rembrandt/pack-v13/：pack.py/repack2.py/pack_v9-v12.py/fdt.py、ramdisk-modules.load(.recovery) 198 行、vendor_dlkm-modules.load 319 行、dt-diff-stock-to-v12.patch、preflight-v9-v13-summary.log、README-first-flash.md、flash-mac.sh。

## v14
- mt6375 chg interrupts hex-rewrite fix <0x00 0x01 0x08 0x0b 0x17 0x1f 0x12 0x13 0x1b 0x2b 0x70>, same-class DT scan only this node. vendor_boot-6.12-v14.img sha256 8dd607b9f23b9eecc6f38e8101080973bde9f3cd0e7961b9d5770ce47ade9bf2. Pending device flash + pstore.

## v15（2027-01-02，只打包未刷）
- 四分项 preflight（dt/binding/modules/ramdisk）必修全修：DT compat 双胞胎 6 节点
  （usb_boost 前置 mt6895-usb-boost+usb-boost、offload、vdec/venc generic vcodec、
  jpgdec、imgsys-isp71，旧名保留）+ 25 条连字符双胞胎属性；thermal-ntc/tsx 不改 DT
  （无 io-channels 依据），README 观察 thermal HAL crash-loop。
  vcodec generic/imgsys match-data 待实机 probe 验证。
- vendor_boot ramdisk table entry 补写 {size=ramdisk_size, offset=0, type=1 PLATFORM}
  （v14 全零）；ramdisk 与 v14 逐字节相同。vendor_boot-6.12-v15.img
  sha256 6b4de292c4e0547118c5b29fe1f108b8f06392308bb5a838aeb8a2069bb6cc73。
- boot 零填充至 67108864 升名 boot-6.12-bakasu-v3.img
  sha256 a43d8901d81bd4f4220a2b220bcad1d40171fbac29cb4b308369d4c04b6186ca。
- vendor_dlkm load 删 trusted_mem.ko（与 tmem_ffa 重复导出）/rust_binder.ko
  （2 符号无提供者），softdep 删 4 条悬空；sha256
  7c4151f54bf6a24da25d23ab5f9ead83e1c55e8e67ae0a2c6317ed611325877a。odm_dlkm 不变。
- flash-mac.sh 预检（文件/SHA256/槽位/解锁/is-userspace/snapshot/分区尺寸+resize），
  失败非零退出不 reboot；顺序 bootloader 先 boot/vendor_boot 再 fastbootd dlkm。
  README 顶部 v15 总览（flags=3 前提+校验法），历史节标注勿照执行。
- 验证：fdtoverlay 合并 stock dtbo PASS、DT diff 恰 31 属性、dlkm fsck+标签、
  load 闭包模拟（含重复导出建模）0 失败、header 全字段回读、flash 脚本 mock 四场景。
  log logs/preflight-v15.log，脚本 rembrandt/pack-v13/pack_v15.py。待实机刷。
