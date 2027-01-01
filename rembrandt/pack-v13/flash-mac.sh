#!/bin/bash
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
