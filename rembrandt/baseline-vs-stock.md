# baseline (run #7) vs stock 模块对照（2026-12-27）

- run: https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52085912451
  (x6871-baseline/user, completed success, Build 5358 actions / 1833.583s)
- Collect 收集 553 个 .ko（递归含子目录），唯一模块名 420 个，与预期一致；
  vermagic 全量一致：553 × `6.12.92-android16-6-g7cc745542612-4k SMP preempt mod_unload modversions aarch64`
- artifact: rembrandt-6.12-x6871-baseline-user-7 (259,641,777 bytes,
  https://github.com/mmeimm/mtest-devel-gki-kernel/actions/runs/52085912451/artifacts/17968736445)
- stock vendor_boot ramdisk: 193 个 .ko；与 baseline 唯一名交集 154 个。
- stock 有、baseline 无：39 个（logs/run7/stock-only-ko.txt），即 rembrandt
  板级 port 的具体清单，其中 cfg80211/mac80211/zram/zsmalloc/pidmap/regmap-spmi/
  industrialio-triggered-buffer 等属 GKI 核心侧（system_dlkm），不需 OOT port；
  真正需 port/启用的板级件：panel-m11r-38-0a-0a-dsc-cmd、fts_touch_spi、
  xiaomi_touch、sc8551、bq28z610、wl2868c、fan53870、mediatek-drm*、
  mtk_charger_*/mtk_pep*/pd_cp_manager/mtk_pd_* 充电栈、mi-memory、simtray 等。
- 下一步：fork 模块仓（当前 token 无建仓权限，fork 待验证）或在 workflow
  sync 后注入 patch；rembrandt.config 替代 X6871.config；cust.dtsi 用
  stock/base DTB 重建。mode=rembrandt 目前仍是 placeholder（实际构建
  baseline），适配落地前不触发，避免假 rembrandt 产物。baseline 不要刷机。
