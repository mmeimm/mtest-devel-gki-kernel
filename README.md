# rembrandt 6.12 GKI — GitHub Actions 构建

Redmi K60E（rembrandt，Dimensity 8200 / MT6895）移植 Linux 6.12 GKI 的 CI 骨架。
本地构建环境受限，改用 GitHub Actions。

## 路线

- GKI 核心：纯 AOSP `android16-6.12-2026-09_r16`（6.12.92，KMI 6），
  官方 `boot-lz4.img` + `system_dlkm.erofs.img`，**不自编核心**。
- OOT 模块：ramabondanp 给同平台 MT6895 的 Infinix X6871 重建的 6.12 全源码模块树
  （`alps-kernel_device_modules` + `alps-vendor_mediatek_kernel_modules`，
  `x6871-android16-6.12` 分支，2026-12-10 冻结归档）。
- 构建流程照他的 manifest 仓 6.12 profile：
  `repo init -b common-android16-6.12-2026-09` + local_manifest 注入模块仓，
  Kleaf/Bazel DDK 构建
  `//kernel_device_modules-6.12:mgk_64_k612_customer_modules_install.user`。
- 目标用户态：官改 HyperOS 4。Bootloader 已解锁。

## 怎么用

1. 把本目录内容推到一个你自己的仓库（建议新建 `rembrandt-6.12-ci`，
   不要塞进 GKI_KernelSU_SUSFS，免得 workflow 互相干扰）：

   ```bash
   unzip rembrandt-6.12-ci.zip -d rembrandt-6.12-ci
   cd rembrandt-6.12-ci
   git init && git add -A && git commit -m "rembrandt 6.12 CI skeleton"
   git remote add origin https://github.com/mmeimmm/rembrandt-6.12-ci.git
   git push -u origin main
   ```

2. GitHub 仓库页 → Actions → "Build rembrandt 6.12 modules" → Run workflow。
   - `mode=x6871-baseline`（默认）：先原样跑通 X6871 模块构建验证 CI 通道，
     预期产物 **420 个 .ko**，vermagic 全为 `6.12.92-android16-6`。
   - `mode=rembrandt`：板级适配入口占位，当前仍构建 baseline 并打 warning，
     适配清单见 `rembrandt/TODO.md`。
   - `variant=user/userdebug`。

3. 产物在 run 页底部 Artifacts：
   `rembrandt-6.12-modules-<mode>-<variant>.tar.gz`（.ko + sha256 + vermagic 清单）
   和 `build.log`。保留 14 天。

## 预期与风险

- **磁盘**：ACK sync + Bazel out 约 60GiB+。免费 runner 清理后约 60-70GiB 可用，
  workflow 已做激进清理并多处 `df -h`；若仍爆盘，考虑 `--depth=1` 已开、
  再砍 sync 范围或换 self-hosted（桌面 Ryzen 5600）。
- **时长**：免费 runner 4 vCPU / 16GiB，单 job 上限 6 小时。
  repo sync（数十 GiB）+ 420 模块全量编译是主要耗时，首次跑大概率 1.5-3 小时。
  Bazel 远程缓存未接（actions/cache 10GiB 上限装不下 .repo + out_bazel，
  缓存收益有限；如需增量构建，考虑拆 job 或 self-hosted）。
- **KMI**：模块必须与官方 6.12.92 KMI 6 严格匹配，workflow 已做 vermagic
  全量检查；完整 ABI 8 道门（`verify-kmi-abi.py`）要等 repack 流程接入。
- **上游冻结**：6.12 profile 已归档不再维护，manifest 仓钉在 commit
  `2caefd9`；模块仓 6.12 分支最后真机验证是 v19-kmi6，冻结版只过了编译。
- **rembrandt 差异**：stock DT 是 5.10 时代，与 6.12 模块 DT 期望的匹配是最大未知数；
  板级驱动（面板/触控/SC8551/相机/指纹等）需从 ProjectRembrandt 5.10 树 port，
  见 `rembrandt/TODO.md`。**baseline 产物不要刷机。**

## 文件

- `.github/workflows/build-rembrandt-6.12.yml` — workflow 本体
- `rembrandt/TODO.md` — 板级适配清单与 CI 预留入口说明
