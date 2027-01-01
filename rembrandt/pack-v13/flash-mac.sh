#!/bin/bash
# rembrandt 6.12 v14+bootv2 一键刷机（Mac）：先 bootloader 后 fastbootd
set -u
cd "$(dirname "$0")"
FB=$(command -v fastboot || echo ../platform-tools/fastboot)
ADB=$(command -v adb || echo ../platform-tools/adb)
"$ADB" kill-server 2>/dev/null; sleep 1
"$ADB" start-server >/dev/null 2>&1
"$ADB" wait-for-device
echo "== bootloader 刷 boot/vendor_boot =="
"$ADB" reboot bootloader
sleep 3
"$ADB" kill-server 2>/dev/null
"$FB" wait-for-device
for i in 1 2 3; do "$FB" flash boot_a boot-6.12-bakasu-v2.img && break; echo "重试 $i"; sleep 2; done
for i in 1 2 3; do "$FB" flash vendor_boot_a vendor_boot-6.12-v14.img && break; echo "重试 $i"; sleep 2; done
echo "== fastbootd 刷 dlkm =="
"$FB" reboot fastboot
"$FB" wait-for-device
"$FB" flash vendor_dlkm_a vendor_dlkm.img || exit 1
"$FB" flash odm_dlkm_a odm_dlkm.img || exit 1
echo "== 开机 =="
"$FB" reboot || echo "reboot 报错没事，长按电源开机"
