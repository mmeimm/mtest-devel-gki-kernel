# rembrandt 6.12 首刷包 v15（2027-01-02，只打包未刷）

## v15 总览（当前唯一刷法，历史节在文末勿照执行）

刷 4 件（a 槽）：

| 文件 | 大小 | sha256 |
|---|---|---|
| boot-6.12-bakasu-v3.img | 67108864 | a43d8901d81bd4f4220a2b220bcad1d40171fbac29cb4b308369d4c04b6186ca |
| vendor_boot-6.12-v15.img | 67108864 | 6b4de292c4e0547118c5b29fe1f108b8f06392308bb5a838aeb8a2069bb6cc73 |
| vendor_dlkm.img | 47943680 | 7c4151f54bf6a24da25d23ab5f9ead83e1c55e8e67ae0a2c6317ed611325877a |
| odm_dlkm.img | 1515520 | 9fc9bc6ab7a1aa5fa2ca7584d99af8f5f0e0a09abdbd3e02bb03c6bd37bdffe4 |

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

<!-- V15-HISTORY-BELOW -->
# 历史记录（v14 及以前，勿照执行）

> 以下全部是旧版本记录，文件名/sha/顺序多已过期或撤销，只作溯源。当前刷法只看本文顶部 v15 总览。

# rembrandt 6.12 首刷包（2027-01-01）

刷 4 件：boot-6.12-bakasu-v2.img / vendor_boot-6.12-v8.img / vendor_dlkm.img / odm_dlkm.img
不刷：dtbo（保持 stock，自编 dtbo 黑屏勿刷）、vbmeta 三件套（现机已 flags=3）、system/product/vendor。
已知缺失：快充不启动、DC 调光无、camera/指纹/功放未 port。root 为 BakaSU。

## 0. 先备份（手机 root shell）
dd if=/dev/block/by-name/boot_a of=/sdcard/para/boot_a.img
dd if=/dev/block/by-name/vendor_boot_a of=/sdcard/para/vendor_boot_a.img
dd if=/dev/block/by-name/dtbo_a of=/sdcard/para/dtbo_a.img
（vbmeta 三件套、vendor_dlkm_a、odm_dlkm_a 已备份）

## 1. fastbootd 扩容 + 刷 dlkm
adb reboot fastboot
fastboot getvar is-userspace        # 必须是 yes
fastboot getvar current-slot        # 必须是 a，不对就停
fastboot getvar snapshot-update-status  # 必须是 none
fastboot resize-logical-partition vendor_dlkm_a 67108864
fastboot resize-logical-partition odm_dlkm_a 4194304
fastboot flash vendor_dlkm_a vendor_dlkm.img
fastboot flash odm_dlkm_a odm_dlkm.img
fastboot reboot bootloader

## 2. bootloader 刷 boot / vendor_boot
fastboot flash boot_a boot-6.12-bakasu-v2.img
fastboot flash vendor_boot_a vendor_boot-6.12-v7.img
fastboot reboot

## 3. 首启验收
进桌面、触控、Wi-Fi、充电/电量（慢充预期）、亮度、声音、基带、重启再进。
抓 log：adb logcat -d > logcat.txt ; adb shell dmesg > dmesg.txt

## 回滚
fastboot flash boot_a boot_a.img（备份）
fastboot flash vendor_boot_a vendor_boot_a.img（备份）
adb reboot fastboot
fastboot flash vendor_dlkm_a vendor_dlkm_a.img（备份）
fastboot flash odm_dlkm_a odm_dlkm_a.img（备份）
fastboot resize-logical-partition vendor_dlkm_a 19460096
fastboot resize-logical-partition odm_dlkm_a 348160
（shrink 被拒可保留扩容尺寸，刷原镜像也能开机）

## 更新 2027-01-01 BakaSU 版
boot 改用 boot-6.12-bakasu.img（6.12.92-android16-6 + BakaSU/SUSFS/BBG/NoMount，permissive cmdline 不变，ramdisk 现机原样）。
构建 run 53086772661；543 .ko 对新内核 CRC 核对 30607 条 0 不匹配，module_layout 一致。
刷 boot_a 时用 boot-6.12-bakasu.img 替换 boot-6.12-permissive.img，其余不变。

## 首刷失败修复（2027-01-01）
卡一屏根因：stock DT regulators 节点无 compatible，6.12 mtk-spmi-pmic 不创建 mt6363/6368 regulator 设备，UFS vcc(VEMC) 永远 -EPROBE_DEFER，分区超时 panic。
修复：新增 dtbo-6.12.img（stock overlay + 两个 regulators compatible），刷 dtbo_a。【已撤销：刷后黑屏，勿刷 dtbo，见二刷修正】boot 用 boot-6.12-bakasu.img（上次误刷 permissive 版）。
顺序：~~fastboot flash dtbo_a dtbo-6.12.img~~【已撤销，勿执行】，其余同前。回滚 dtbo_a 刷备份 dtbo_a.img。

## 2027-01-01 二刷修正（dtbo 黑屏）
- dtbo-6.12.img 刷后黑屏，**不要再刷它**，dtbo_a 恢复 stock 备份 dtbo_a.img。
- regulator compatible 改写进 vendor_boot base DTB：刷 vendor_boot-6.12-v2.img 代替 vendor_boot-6.12.img。
- boot 用 boot-6.12-bakasu.img，其余 dlkm 不变。

## 2027-01-01 三刷修正（v2 表项偏移 bug）
- 二刷 v2 仍卡一屏根因：vendor_boot-6.12-v2.img 的 DTB 表项 offset 写 64，实际 FDT 在 80（多了 16B 填充），LK 按表项读到全零，compatible 修复根本没生效。v2 已删，勿刷。
- v3 修正：表项 offset=64、FDT 在 64、dtb_size=327745，ramdisk 与 v2 逐字节相同，base DTB 含 mediatek,mt6363-regulator / mediatek,mt6368-regulator。sha256 fe622b9249123a576740fbd355c81cfe548d36c1b13016a5cdf114986caca2b2。
- stock dtbo overlay 不含 regulators 节点，不会覆盖 base compatible；dtbo 继续保持 stock 不刷。
- 刷法不变：dlkm 已扩容可跳过 resize；boot 用 bakasu，vendor_boot 用 v3。

## 2027-01-01 四刷修正（v3 header 字段写坏，刷前预检）
- Tian 判断 v3 还有问题，预检证实：v3 vendor_boot header_size 字段被写成 327745（应为 2128），dtb_size 写成 327761（应为 327745，dtbo total）。LK 按 header_size 解析可能拒/错位，v3 勿刷。
- v4 只改这 4 字节：header_size=2128、dtb_size=327745，其余与 v3 逐字节相同。sha256 67e27c17f6ba28d3ce918eac169488acfbe2f47e9a13d44db618ca3040b4570b。
- 预检其余项全过：boot header v4/kernel gzip/ramdisk cpio/cmdline permissive；vendor ramdisk lz4 cpio 完整、200 ko modules.load 全存在 dep 闭包；DTB 表项 offset=64 FDT 魔数对、base 含 mt6363/mt6368 regulator compatible、stock overlay 无 regulators 不覆盖；dlkm erofs fsck rc0；一阶段 ufs/phy/regulator/clk/pinctrl/iommu 全在 ramdisk load。
- 首刷 log 其余 fail 判定：mtu3 vusb33/mmc -517 同为 regulator defer，通电后应解；disp iommu -22（smicomm phase1）不在 UFS 链，可能影响显示不挡分区；spmi IRQ/dramc/emiisu/mmqos 非致命。
- 刷法不变：vendor_boot 用 v4，dtbo 保持 stock。
Mac 一键：bash flash-mac.sh（自动 fastbootd 刷 dlkm、bootloader 刷 boot/vendor_boot v4、开机，含 Mac fastboot USB pipe 重试）

## 2027-01-01 五刷预修（v5，首刷 log 全部已知卡点预修一轮）
- vendor_boot 用 vendor_boot-6.12-v5.img（sha256 97e02069955d8f1af41c53545daa32ccc106b8fc8238af513a5403b71739bbbc），v4 已删勿刷。ramdisk 与 v4 逐字节相同，只改 base DTB 属性（值全部抄 stock 下划线属性/5.10 头文件，不编值）：
  dramc 连字符副本（fmeter-version 等 8 项）、emiisu ctrl-intf、disp/mdp iommu smicomm 链 4 条 mediatek,smi-supply、disp_aal mtk-dre30-support/mtk-aal-support/aal-dre3、mml_aal sram-curve/his-base、cq_dma clocks、mt6375 auxadc isink-load-supply、mt6375 chg 追加 usbid_evt IRQ 0x70、mt6685 clkbuf compatible + audclk 节点、spmi irq-event-en。fdtoverlay 合并 stock dtbo 验证通过，regulator compatible 保留。
- vendor_dlkm.img 已更新（sha256 0deb27fa167c9bda5c5f15f0ec73978ffa8f02e2f22775a05aa282c3008beef8）：modules.load 318->319，补 snd-soc-fs1599，前移 tmem_ffa/mtk_fpsgo_v8/mtk_sbe_ioctl/mtk_sbe；裸 insmod 模拟 0 失败（改前连锁挂 15 件含 mali）。erofs fsck rc0。
- sepolicy 未预打全域 permissive：靠 boot cmdline permissive + BakaSU 首启 setenforce 0，抓 avc 后再收紧。
- 预计 v4/v5 自解：UFS/MMC 分区、mtu3 vusb33（USB adb）、FTS avdd（触控）、dvfsrc vcore。
- 仍不确定（无依据不编值，需新 pstore/X6871 6.12 DT）：mmqos HRT icc、spmi P/M2 IRQ、wdt/dvfsrc/mml-aal IRQ、low_battery_throttling 新表、rt5133/rt6160 I2C NACK、mt6685 tb-clkbuf/gps、HAL ioctl/sepolicy 实际拦截。
- 刷法不变：先 bootloader 刷 boot(bakasu)+vendor_boot v5，再 fastbootd 刷 vendor_dlkm/odm_dlkm，dtbo 保持 stock。Mac 一键 bash flash-mac.sh 已更新 v5。

## 2027-01-01 六刷预修（v6，disp iommu -22 / mtk_drm DT 契约核实）
- vendor_boot 用 vendor_boot-6.12-v6.img（sha256 e8aa828281518c33167bc1a0ddc816d029f6c67225020bbf109c4005943d9f32），v5 已删勿刷。ramdisk 与 v5 逐字节相同，只改 base DTB；header_size=2128、DTB 表 entry offset=64、dtb_size=330521，fdtoverlay 合并 stock dtbo 验证通过，mt6363/mt6368 regulator compatible 保留。dtbo 继续保持 stock 不刷，刷法不变（flash-mac.sh 已同步 v6）。
- 根因（6.12 模块反汇编核实，源码不在本地）：① disp/mdp iommu -22 = 最后一个 larb 的 mediatek,smi-supply 链缺失；v5 补的 4 条值是十进制 phandle 被写成十六进制（0x150/0x151/0x154/0x156 指向 cm_mgr/fpsgo/mobicore/fingerprint），且 6.12 格式是 <phandle 0> 两 cell。v6 按 stock mediatek,smi 逐项改名补 mediatek,smi-supply=<phandle 0> 到全部 49 个 larb/smi-common/smi-pd 节点（gce/vcp 仍读 mediatek,smi 不动）。
- ② disp_mutex -22 = 6.12 读 dispsys-num（连字符），stock 只有 dispsys_num；v6 给 dispsys_config/disp_mutex 补 dispsys-num=<2>（抄 stock 值）。ovlsys-num 无 stock 值、驱动默认 0，不补。
- ③ cmdq-config 节点缺失（cmdq_util_init 报错退出）；v6 新增 /soc/cmdq-config：gce-core-num=<2>（stock 有 2 个 GCE 节点）、cmdq-first-err-disable=<0 0>（每核一位，0=不禁用即默认行为）。
- ④ 同类连字符副本（值全抄 stock 下划线属性）：gce default-tokens/dma-mask-bit/gce-in-vcp、mdpsys_config dma-mask-bit、disp_ccorr ccorr-bit/ccorr-num-per-pipe/ccorr-linear、disp_gamma gamma-data-mode/color-protect-*、disp_dither pure-clr-det/pure-clr-num/pure-clr-rgb；并修正 v5 aal-dre3 十进制误写（0x220/0x222 -> 0xdc/0xde，即 disp_mdp_aal 节点 phandle）。
- 未补（无依据）：ovlsys-num、spr-ip-type、gce-hwid（驱动按 probe 顺序自动编号）。interconnect 节点补 #interconnect-cells=<1>（抄 stock #mtk-interconnect-cells，消 OF phandle 误报）；reserved-memory 的 me_cmdq_reserved 由 LK 启动时以 mblock 节点注入，不在 base DTB 里改。

## 2027-01-01 外部评估核实（v6）
- 成立并已修：disp/mdp iommu -22 是 6.12 属性改名 mediatek,smi→mediatek,smi-supply（两 cell），v5 补的 4 条 phandle 十进制误写十六进制链是断的；v6 按 stock 逐项补 49 节点，另补 dispsys-num、cmdq-config 节点及连字符副本，修 aal-dre3 误写。vendor_boot 用 v6，v5 已删。
- 不成立：ramdisk 200 早期驱动不反向依赖 vendor_dlkm 111 签名模块（排他依赖 0，唯一 zram→zsmalloc 两边都有）；MFD 子节点 compatible 全齐，缺的 rt5133/regulators 与 sound 配置节点本来不建设备。
- 电量：bq28z610 真读电量计，I2C 全失败默认约 14%/25°C 不报 0；pd/sc stub 不产生 capacity=0。真缺口是 6.12 无人注册 Android 读的 battery 节点（mtk_battery_manager 要 DT 节点且报假值），已改 ci 副本 bq28z610 注册 battery 并钳最低 1%，需推仓 CI 重编后才进镜像，当前包未含。
- 盯防清单（不能预修）：过一屏无 panic 直接重启先查 pstore 末尾 init 行，疑 bpfloader reboot_on_failure 或 scp/connsys 固件看门狗；sepolicy 靠 permissive+BakaSU setenforce 0，抓 avc；Mali r54 Magisk 时机若 SF 先加载原厂库会黑屏，必要时把 r54 库合入 vendor；HAL ioctl/ueventd 节点权限首启看 logcat/dmesg。

## 2027-01-01 外部评估第五轮核实（v6 不变）
- TEE/加密不成立为缺口：gz_* 全家+tee/mcDrvModule/isee/rpmb 全在，vendor_dlkm load gz 在 59-67、tee 298；fstab metadata 无 dm-default-key 标志，userdata inlinecrypt aes-256-xts/cts v2+inlinecrypt_optimized 无 wrappedkey；内核 BLK_INLINE_ENCRYPTION/SCSI_UFS_CRYPTO/FS_ENCRYPTION_INLINE_CRYPT 全 =y。SMC/TA 交互实机未验，挂 /data 失败先看 vold/keymaster log，勿格式化 /data。
- modules.load 时机不成立：zram 一阶段 ramdisk 199/200（顺序反靠 dep 解析，vendor_dlkm 284/285 正确兜底），usb_f_fs/libcomposite/configfs/dm-*/crypto 核心是 GKI 内置无 .ko 可补，mtu3/phy/tcpc 在 ramdisk 前段同 stock。必补无。
- 屏驱 ABI 不成立：m11r 同树编译、引 mediatek_v2/mtk_panel_ext.h 并链接同树 target，非小米预编译。mmqos-mt6895/scpsys-mt6895 在，属性缺失 probe 可容忍。
- 6896Z 串台无证据：mediatek-cpufreq-hw/cdc_eem/soc_temp_lvts/mrdump/aee 在；cpufreq-hybrid/EEM 完整链未实证，中后段无日志硬重启疑 OPP/欠压或 devapc。
- 内核配置：ASHMEM=y、MEMFD_CREATE=y、BINDERFS=y、binder 设备三件齐、RUST binder 是 =m 非默认。
- 本轮无镜像改动，继续刷 v6 包。
- 补充：mmqos 缺 mediatek,larbs-supply/commons-supply 改名属性，probe 容忍、仅 larb 电源投票降级；真缺口是 DT cpuhvfs（mediatek,cpufreq-hybrid/EEM efuse 校准）无对应 ko，内核是否内建未证实，首启查 dmesg cpufreq/eem 与 /sys cpufreq 节点。

## 2027-01-01 第六轮预修（boot v2 + vendor_boot v7，clk/pd + cgroups 盯防）
- boot 用 boot-6.12-bakasu-v2.img（sha256 35f38dfa1c955fd2ebe5df73f0617ceed72f7f32b827fb099f7d185a3b4b3c14），旧 boot-6.12-bakasu.img 已删。只改 header cmdline 一处：`androidboot.selinux=permissive clk_ignore_unused pd_ignore_unused`（与旧 boot diff 仅 cmdline 字段 35 字节，kernel/ramdisk 不变）。防 late_initcall clk_disable_unused/genpd_power_off_unused 关掉 LK 预开、驱动未引用的时钟/电源域致无日志黑屏；进桌面稳定后再考虑去掉做功耗收敛。
- vendor_boot 用 vendor_boot-6.12-v7.img（sha256 11a536482540e54624848d9a90307de8a5935659095b4316a84b472ec9861137），v6 已删。ramdisk 与 v6 逐字节相同，只改 base DTB /chosen bootargs 末尾追加 `clk_ignore_unused pd_ignore_unused`（dtb_size 330521->330557，header_size=2128，DTB 表 entry offset=64，fdtoverlay 合并 stock dtbo 验证通过，regulator compatible 保留）。原因：实机 log 证明 boot header 的 androidboot.* 被 LK 放进 bootconfig、不进 kernel cmdline，非 androidboot 参数去向未证实；DT chosen bootargs 已证实进 kernel cmdline（firmware_class.path 即由此生效），双写保底。
- 刷法不变：先 bootloader 刷 boot v2 + vendor_boot v7，再 fastbootd 刷两 dlkm，dtbo 保持 stock。flash-mac.sh 已同步。
- **刷前必查 cgroups（手机现系统 root shell，我们无 vendor 镜像无法本地证实）：**
  ```
  ls -l /vendor/etc/cgroups.json /system/etc/cgroups.json /odm/etc/cgroups.json /vendor/etc/task_profiles.json /system/etc/task_profiles.json 2>&1
  cat /vendor/etc/cgroups.json; echo ---; cat /system/etc/cgroups.json
  grep -n -i -C3 'schedtune\|stune\|Optional' /vendor/etc/cgroups.json /system/etc/cgroups.json /odm/etc/cgroups.json /vendor/etc/task_profiles.json /system/etc/task_profiles.json 2>/dev/null
  ls -ld /dev/stune /dev/cpuset /sys/fs/cgroup; cat /proc/cgroups; mount | grep cgroup
  ```
  本地证据：vendor ramdisk 的 system/etc/cgroups.json 只有 Cgroups2 一项无 schedtune；stock 5.10 与 6.12 内核均无 SCHED_TUNE、均有 UCLAMP，即 stock 本来就挂不了 schedtune，vendor 若声明必然 Optional 或靠 uclamp。判定：schedtune 不存在、或存在且 "Optional": true、且 /dev/stune 本来没挂 -> 无新增风险可刷；若 schedtune 存在且无 Optional，先停把文件发回再刷。
- 盲区盯防清单：
  - firmware_class.path：不用加，base DT chosen bootargs 已有 firmware_class.path=/vendor/firmware，v7 保留，实机 kernel cmdline 已生效；ueventd.rc 亦有 /vendor/firmware。早期 regulatory.db/触控固件 -2 是 vendor 未挂载时序，靠重试兜底。
  - selinux LK 覆写：permissive 已有实机生效证据（avc permissive=1），可能性低。首启查 `cat /proc/bootconfig; getenforce`（/proc/cmdline 无 androidboot.selinux 是预期，它在 bootconfig）；bootconfig 变 enforcing/缺失=LK 覆写，bootconfig permissive 但 Enforcing=init 时序问题。
  - mrdump/aee 抢 pstore：静态不成立。mrdump/aee 家族在 ramdisk load 前段与 stock 同序，mtk_ram_console.ko 不存在；合并 DT reserved-memory 只有 vcp_share/ssmr/ssheap 动态分配，无 ramoops/mblock 节点，ramoops 区域由 LK 运行时注入。运行时地址本地无据，首启查 `ls /proc/device-tree/reserved-memory/; dmesg | grep -iE 'ramoops|mrdump|minirdump|reserved'` 看是否交叠；抓 log 趁早别反复重启。
  - mcDrv vs MiTEE：mcDrv 会 probe /mobicore（trustonic,mobicore，与 stock 逐字相同），但节点无 trustonic,real-drv、ko 含 dummy driver 字样，大概率 dummy；真驱动是 isee（utos 有 real-drv）与 GenieZone gz（trusty mtee）。mitee 字样 DT/模块 0 出现，三套 stock 即共存，无冲突证据（dummy 为推断）。
  - VCP/SCP/ccci 看门狗：mtk_wdt/vcp/scp/ccci 家族全在 load。盯防 30-60s 无 panic 硬重启，dmesg 盯 [VCP]/[SCP] not ready/wdt timeout、ccci MD_WDT。
  - 功放 audioserver：speaker_amp 节点 goodix,tfa9874 无匹配 ko（fs1599/mtk-sp-spk-amp alias 均不匹配、不会 probe），扬声器预期无声；其余音频链对齐。盯防 AudioFlinger/audioserver 反复报错挡 boot_completed，抓 logcat 与 /proc/asound/cards。
  - cpufreq-hybrid/EEM 无对应 ko（6.12 GKI 不内建）：不卡开机，CPU 跑 LK 初始频率；盯防 PowerHAL/perfd/mi_thermald 因读不到 cpufreq 死循环。

## 第七轮盯防（2027-01-01）
- 注意：首刷死在一阶段，未进 second-stage；avc permissive 证据来自 stock log。
- ged.ko 有 `Failed to region_num, it must be %d` 报错串，GE_ALLOC_STRUCT_NUM 22 vs 旧 libged 18 风险成立但数值未静态定案；卡画面 grep ged_dispatch，修法 CI 改 ged 兼容 18 或换 r54 libged。
- dma_heap：mtk_mm_heap 注册名 mtk_mm 与 stock 同名，ramdisk modules.load 第 59 行早期加载；system_heap 同。
- androidboot.* 进 bootconfig 不进 kernel cmdline：关机充电/meta 模式可能异常，正常开机默认模式。
- hang_detect：aee_hangdet/monitor_hang 在模块集，盯 100-120s 硬复位；hf_manager 在 vendor_dlkm load 第 87 行，盯 system_server 挂死；vold FBE inlinecrypt 无 wrappedkey，挂 /data 失败勿格式化。
- 一眼排查：grep -E "ged_dispatch|csf|dma_heap|hang_detect|vold|gralloc|mtk_drm"

## 2027-01-01 v8（bq28z610 battery + ged 18/22 兼容，CI 重编）
- CI run 53138938769（rembrandt/user）success，543 .ko，vermagic 6.12.92-android16-6 全一致。推仓：bq28z610.c/.h（battery psy）、rembrandt/port-batch5/inject.py（ged）、workflow。
- ged 定案：上游 alps-kernel_device_modules x6871-android16-6.12 分支 drivers/gpu/mediatek/ged/src/ged_ge.h GE_ALLOC_STRUCT_NUM=22，ged_dispatch 原要求输入 92B（4+22*4），stock libged 发 18 region=76B 被拒（Failed to region_num）。v8 改 ged_main.c 接受 18 或 22：只拷实际发送字节进零填充 22-region 缓冲，缺的 region_sizes[18..21] 补 4，ged_ge_alloc 仍强制 22，不越界读用户缓冲。
- bq28z610 注册 battery psy（已有则跳过）、capacity 钳最低 1%（真空包仍报 0），新 ko 含 "registered battery psy from gauge"。
- vendor_boot 用 vendor_boot-6.12-v8.img（sha256 688884061550a8f9d77d72220edc8276ffa65f0e8c76271606992ba09ba4d41e），v7 已删勿刷。与 v7 差异仅 ramdisk 内 bq28z610.ko（cpio 1141 条目逐项比对仅此一件不同）；base DTB 逐字节不变（dtb_size 330557，header_size 2128），header 仅 ramdisk_size 字段变。
- vendor_dlkm.img 已更新（sha256 1c810879c85e3b7584948b99aaea8dd95a7957810a58c52cdefde57984694a8c）：530 文件 / modules.load 319 不变，仅换 ged.ko（load 第 23 行）+ bq28z610.ko（文件在、load 无，靠 ramdisk 副本早期加载）；erofs fsck rc0，旧 root 重打可逐字节复现旧镜像验证打包参数无误。
- 刷法不变：boot bakasu-v2 + vendor_boot v8（bootloader），再 fastbootd 刷 vendor_dlkm/odm_dlkm，dtbo 保持 stock。flash-mac.sh 已同步 v8。首启验收加：电量显示（battery psy）、grep -E "registered battery|ged_dispatch|Failed to region_num" dmesg。

## 2027-01-01 v9（DT 错值修正 + mmqos/连字符双胞胎 + genpd39 + modules.load 顺序）
- vendor_boot 用 vendor_boot-6.12-v9.img（sha256 7d75602978e8b37c92c6c80ab3ace556c2f9a54f2a272fb63cc6187398a07f60），v8 已删勿刷。boot bakasu-v2、两 dlkm、dtbo stock 不变；刷法不变，flash-mac.sh 已同步 v9。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size=334667、ramdisk lz4 legacy、64MiB 填充。
- base DTB 必修1 错值修正（自写 FDT 编辑写十进制原值并回读核对，避 fdtput 十六进制坑）：dramc crystal-freq=<52> pll-id=<1292 256 8> mr4-rg=<144 65535 0> shu-lv=<1292 196608 16> shu-of=<2304> ckdiv4-ca=<3700 4 2 3700 4 2> 并补 pll-md=<2372 256 8 2372 256 8>；mml_aal0/1 sram-curve-base=<4608> sram-his-base=<1536>；spmi irq-event-en=<0x80000000 0 0 0 0>；cq_dma clocks=<37 6>；mt6375 auxadc isink-load-supply=<121>。
- mmqos：/soc/interconnect 补 mediatek,commons-supply=<150 0 151 0>、mediatek,larbs-supply（30 个 larb 两 cell，值按 preflight-v9-dt.log）。
- 连字符双胞胎子集（值 raw 照抄下划线版）：SCP（含 scp_dvfs）/VCP/CCCI（mddriver/dpmaif/ccifdriver/MD1 src-pin，MD1 下划线版在 stock overlay、base 只有 phandle，按 log 原值 <0 1>/<1 2> 补）/音频（adsp/adspsys/snd_audio_dsp mtk-dsp-*/snd_scp_ultra/audio_sram）/clkbuf srclken-rc/mml event-*（含 event-sw-rst-done）；另 disp_mdp_aal@1400c000/1440c000（已核 compatible mediatek,mt6895-dmdp-aal）补 mtk-dre30-support=<1> mtk-aal-support=<1>。
- genpd domain39：APU iommu@19010000/19015000 的 power-domains=<4 39> 无效，删该属性保 probe，mediatek,apu_power=<202> 保留（域常开换 probe 通过）。
- ramdisk modules.load + modules.load.recovery（200->198 行，ko 文件保留）：删 clk-disable-unused、mtk-pm-domain-disable-unused 两行（一阶段不再关 151 时钟/disp 电源域）；mt6368-regulator 移到 mt6363-regulator 后（load 36/37，recovery 37/38）；zsmalloc 在 zram 前（load 交换为 197/198，recovery 原本 152/153 已正确不回swap）。cpio 其余 1139 条目不变。
- 验证全过：FDT 自写解析+dtc 反编译 rc0、DT diff 恰 104 属性=预期集、fdtoverlay 合并 stock dtbo rc0（merged 1687 节点，mt6363/mt6368 regulator compatible 保留，新 supply/clocks phandle 全解析；唯一 unresolved *-supply 是 stock overlay 原有 irtx_pwm pwm-supply）、modules.load/recovery 文件全在且 dep 闭包 198/198 无缺失、lz4 legacy 回读 roundtrip。
- 首启盯防：dmesg 查 genpd domain 39 刷屏、disable_unused 关时钟、mmqos/dmdp-aal probe、scp/vcp/ccci/音频 probe 是否消失/改善；其余盯防同 v8 节。

## 2027-01-01 v10（DT compatible/apu-power + modules meta + dlkm 权限/标签，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v10.img（sha256 d1fe333d16e056c2a98404e630186c47718df223c9fe8a79d91d8bb9384f1ba0），v9 已删勿刷。boot bakasu-v2 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v10。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size=334722、ramdisk lz4 legacy、64MiB 填充。
- base DTB 只改 6 属性（其余不动，diff 审计恰 6 项）：disp_spr@14014000/14414000 compatible mediatek,mt6895-disp-SPR 改小写 mediatek,mt6895-disp-spr；disp_pwm0@1100e000 mediatek,mt6895-disp-pwm 改 mediatek,mt6895-disp-pwm0；scp_dvfs mediatek,scp_dvfs 改 mediatek,scp-dvfs；APU iommu@19010000/19015000 补 mediatek,apu-power 连字符副本（值照抄 mediatek,apu_power=<202>）。fdtoverlay 合并 stock dtbo 验证通过，mt6363/mt6368 regulator compatible 保留。
- ramdisk：按 ramdisk 200 ko 集 depmod 重生成 modules.alias/modules.softdep 并过滤坏行（删 alias 坏行 `alias mt6895 mt6368 soc card mt6895_mt6368`、修 softdep NBSP/缺空格、删不存在的 mi_page_pool 条目；指向本分区外模块的 softdep 目标保留（soft 依赖，格式已修））；modules.load/recovery 与 modules.dep 不变，dep 闭包验证通过。cpio 只变 alias/softdep 两条目。
- vendor_dlkm.img 已重打（sha256 dbbaab2dd97e863b81266c1e3cc5c3b5e4e5462917989dac76b380f3da6c06b1）、odm_dlkm.img 已重打（sha256 9fc9bc6ab7a1aa5fa2ca7584d99af8f5f0e0a09abdbd3e02bb03c6bd37bdffe4）：目录 755/文件 644、补 stock etc/build.prop、每分区按本分区 ko 集 depmod 重生成 modules.alias/dep/softdep 并过滤坏行、mkfs.erofs 带 file-contexts 打标签（/ 与 lib/modules 及 ko 为 vendor_file、etc 为 vendor_configs_file，与 stock 对照）、fsck 验证通过、modules.load 顺序不变、ko 字节不变。
- 验证：vendor_boot 回读 header/DTB 表/compatible/apu-power 全对；dlkm 提取回读权限/build.prop/load 顺序/ko 字节/meta 格式/标签逐项对。log：logs/preflight-v10-pack.log。

## 2027-01-01 v11（音频 compatible 定案 + disabled/reserved/prop/firmware 全核，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v11.img（sha256 ff1b3b122a6ef2b58cf6e972f5fa59b9fd00960024129ba8681cd20b8208ebbe），v10 已删勿刷。boot bakasu-v2、两 dlkm 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v11。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size=334722、ramdisk 与 v10 逐字节相同、64MiB 填充。
- base DTB 只改 2 属性（diff 审计恰 2 项）：/snd_scp_ultra compatible mediatek,snd_scp_ultra 改 mediatek,snd-scp-ultra（snd-soc-mtk-scp-ultra.ko alias，vendor_dlkm load 第40行）；/snd_audio_dsp mediatek,snd_audio_dsp 改 mediatek,snd-audio-dsp（snd-soc-audiodsp-common.ko alias，load 第35行）。不改则 ko 加载但 probe 永不发生。
- 定案不动：/soc/dsi_te compatible `mediatek, dsi_te-eint` 空格必须保留（驱动查 mediatek, DSI_TE-eint，of_compat_cmp=strcasecmp，空格参与比较；merged 后 status=okay）；/soc/slbc@00113c00 status=enable 保持（驱动 strcmp enable，改 okay 反而关功能）。
- disabled 全核：merged 真 disabled 仅 2 个且 stock 本来如此（mmc@11242000 host-index=2 无卡槽、usb-phy fpga-u3phy 无驱动真 PHY 是 xsphy），疑似应 enable=0，无 v11 回归。
- reserved-memory：文件内仅 3 动态节点与 stock 逐字相同，scp/sspm/mcupm/adsp/connsys/mali-csffw/ccci/apu 的 reserved 节点 stock 文件同样缺、靠 LK 运行时补 DT，不凭文件证据新造节点/地址。实机查 /proc/device-tree/reserved-memory、/proc/iomem、dmesg grep -E "cannot lookup reserved|no memory-region|no node for reserved"。
- prop/init：v10 ramdisk 非 ko 条目 935 项与 stock 逐字节相同，prop.default/fstab/rc/sepolicy/init 全 stock 原样，版本叙事 Android12/SDK31/V816 与 dlkm build.prop 一致，无 v10 引入不一致；现机用户态真实版本本地无法核对。
- firmware= 清单：全集仅 3 ko/10 条（cfg80211 regulatory.db(.p7s)、r8152 rtl_nic/*.fw 7 条、xhci-pci-renesas renesas_usb_fw.mem），均不在 ramdisk/dlkm，预期 /vendor/firmware，缺失只影响 USB 网卡/不存在的 PCI xHCI，不挡开机；硬编码固件（wlan/scp/vcp/ccci/fts/mali）预期在现机 vendor/odm 原地，首启 dmesg grep firmware 实测。
- 验证：vendor_boot 回读 header/DTB 表/2 compatible/ramdisk 字节全对，fdtoverlay 合并 stock dtbo PASS，regulator compatible 保留。log：logs/preflight-v11.log（分项 preflight-v11-a/b/c.log）。

## 2027-01-01 v12（P1 regulator 双胞胎/interrupt-names 纯加 + 删悬空 softdep，只打包未刷）
- vendor_boot 用 vendor_boot-6.12-v12.img（sha256 27f630bbd8f57d854d80fc542e0f5603bb80d1f1a4bc7c8638d5219bb963c398），v11 已删勿刷。boot bakasu-v2、两 dlkm 不变、dtbo 保持 stock 不刷；刷法不变，flash-mac.sh 已同步 v12。header_size=2128、page=4096、DTB 表 entry offset=64、dtb_size=335337、ramdisk lz4 legacy、64MiB 填充。
- base DTB 纯加 30 属性（diff 审计 base 与 merged 均恰 30 项=预期集，旧名全保留）：mddriver 补 md-vmodem-supply=<99>/md-vdigrf-supply=<101>（连字符版，抄下划线原值）+ dvfsrc-vcore-supply=<112>（ccci mandatory）；dispsys_config/mmlsys_config/jpgenc×2/vdec_gcon/venc_gcon×2 补 mmdvfs-dvfsrc-vcore-supply=<112>；mdp@1f000000 补 isp-dvfsrc-vcore-supply=<112>；camisp 补 dvfsrc-vmm-supply=<226>、seninf_top 补 dvfs-vmm-supply=<226>（互补对方要的名字）；mt6368codec 补 reg_vaud18-supply=<399>、mt6363-auxadc 补 isink_load-supply=<121>、mmc/ufshci 补 dvfsrc-vcore-supply=<112>；usb0/1 补 vbus-supply=<269>、xhci0/1 补 vbus-supply=<269>+vusb33-supply=<254>（bulk mandatory）、extcon_usb1 补 vbus-supply=<269>；interrupt-names 补 gce@1e980000/1e990000=["mtk_cmdq"]、usb0/1=["device"]、xhci0/1=["host"]（interrupts 值不变）。
- phandle 核对：99/101/112/121/226/254/269/399 在 base 与 merged（base+stock dtbo）同指同一 regulator 节点（VBUCK6/VBUCK1/dvfsrc-vcore/ISINK_LOAD/vmm-proxy/VUSB/mt6375 chg-otg/VAUD18），overlay 合并后 30 属性全在、未被覆盖，regulator compatible 保留，merged 1687 节点。
- ramdisk 只删 modules.softdep 3 条悬空行（clkbuf pre mt6687-core、clkbuf pre mt6397、mtk_afe_external post mediatek-drm，三模块 ramdisk 内均不存在；clkbuf pre mt6685-core 保留），cpio 其余条目逐字节不变、lz4 legacy 回读 roundtrip。vendor_dlkm 内同名 3 条未动（二阶段 softdep 悬空只留 log 噪声，本轮只重打 ramdisk）。
- 未动（P2/无据不编）：spmi 时钟名映射与 7 个中断名、disp_pwm clocks（main 值不明）、mml_aal interrupts（SPI 不明）、scp dvfsrc-vscp（无 regulator 节点）、irtx_pwm pwm-supply-supply（置信中）、mali interrupt-names 大小写；pinctrl 角度（v12-b）无必改、加载顺序角度（v12-c）无必改，modules.load 顺序不变。
- 验证：vendor_boot 回读 header/DTB 表/30 属性全对，fdtoverlay 合并 stock dtbo PASS，dtc 反编译 rc0。log：logs/preflight-v12.log（分项 preflight-v12-a/b/c.log，打包 preflight-v12-pack.log）。

## 2027-01-01 v14（外部 AI 五条盲区核实，只打包未刷）
- （本节原称 v14，实为 v13 改名版：与 v12 逐字节相同，sha256 27f630bb…c398，已删勿刷。真 v14 是文末 mt6375 chg interrupts 修复版 sha256 8dd607b9…bf2，亦已被 v15 取代。）五条核完无必修项。
- 偏移：vendor_boot header 与 stock 逐字段一致（kernel_addr=0x40000000、ramdisk_addr=0x66f00000、tags/dtb_addr=0x47c80000、page=4096、header_version=4、header_size=2128），正合 BoardConfig base=0x3fff8000+kernel_offset=0x8000/ramdisk_offset=0x26f08000/dtb_offset=0x07c88000。boot header v4 与 stock 一致（header_size=1584），仅 cmdline 多 permissive clk_ignore_unused pd_ignore_unused。
- 阶段隔离：ramdisk 200 ko 的 modules.dep 依赖全部在 ramdisk 内（missing=0），modules.load 198 行全在 dep 集；modules.dep 与 vendor_dlkm 镜像均无 system_dlkm 路径残留。
- 合并 DTB：fdtoverlay base+stock dtbo 成功，regulator compatible（mt6363/mt6368）、smi-supply 51 处、clk_ignore_unused 全保留，__symbols__ 完整。
- reserved-memory 与 stock 逐字相同（3 动态节点），无 ramoops 节点（LK 运行时注入，与 stock 一致）。
- fstab 无 system_dlkm 行；无 boot_devices 参数（与 stock 一致），UFS 节点 /soc/ufshci@112b0000。
- log：logs/review8-check.log。

## 2027-01-02 review9（外部 AI 最后 4 点核实，只打包未刷）
- 点1 boot_devices：镜像内无此参数且与 stock 一致。boot header cmdline 仅 permissive/clk/pd 三项（stock 为空）；vendor_boot cmdline 两边同为 bootopt=64S3,32N2,64N2，bootconfig_size 两边同为 0；DT chosen bootargs 无 boot_devices，merged 无 /firmware/android 节点。首刷 pstore 实证 LK 运行时注入 bootconfig（Load bootconfig: 700 bytes），boot_devices 由 LK 生成、非镜像携带；UFS sysfs 名 112b0000.ufshci（节点 /soc/ufshci@112b0000，compatible mediatek,mt8183-ufshci），与 stock 同址同名，无路径错位引入。首启查 cat /proc/bootconfig 核对 androidboot.boot_devices 含 112b0000.ufshci。
- 点2 UFS 前置链：节点与模块全在 ramdisk 且序在 UFS 前。modules.load：mtk-spmi-pmic 33、spmi-mtk-pmif 34、mt6315-regulator 35、mt6363-regulator 36、mt6368-regulator 37、mtk-scpsys 39、mtk-scpsys-mt6895 40、mtk-dvfsrc 46、mtk-dvfsrc-regulator 47、phy-mtk-ufs 88、ufs-mediatek-mod 89（stock 同序，mt6368 stock 在 82、v9 前移）。DT：spmi@1c804000 compatible mediatek,mt6895-spmi，pmic@4=mt6363/second_pmic@5=mt6368，regulators compatible 已补（mt6363/mt6368-regulator）；power-controller@1c001000 compatible mediatek,mt6895-scpsys；dvfsrc@1c00f000 compatible mediatek,mt6895-dvfsrc 含 dvfsrc-vcore 子节点；ufshci 有 vcc/vccq/dvfsrc-vcore-supply 与 power-domains，无 phys 属性与 stock 逐字相同（首刷 phys node not found 为 stock 同样形态，非新增）。-517 剩余变量只剩 ATF/SMC 与 probe 时序，靠 pstore 定。
- 点3 观察：一阶段自移植显示/内存堆（mediatek-drm/gateic/panel-m11r 去 mi_disp 版/mtk_mm_heap）首次上机，pstore grep -E "mtk_drm|panel-m11r|gateic|mtk_mm|dma_heap"。
- 点4 观察：v14 卡一屏且 pstore 无一阶段挂载报错时，纯官方 boot 对照组切分 BakaSU+BBG+NoMount+SUSFS hook 问题（注意官方 boot-lz4 无 ramdisk，须配现 generic ramdisk 重打包后对照，勿直刷）。
- 抓 pstore：卡一屏等看门狗自动重启，勿长按电源硬关机丢 RAM 日志。
- log：logs/review9-check.log。镜像不变（v14），仅 md 更新重打 zip。

## v14
- mt6375 chg interrupts 十六进制二次误写修复: <0x00 0x01 0x08 0x0b 0x17 0x1f 0x12 0x13 0x1b 0x2b 0x70>（usbid_evt=0x70）。全 DT 同类扫描仅此一处。vendor_boot-6.12-v14.img sha256 8dd607b9f23b9eecc6f38e8101080973bde9f3cd0e7961b9d5770ce47ade9bf2。其余镜像不变，dtbo 保持 stock，勿格式化 /data。
