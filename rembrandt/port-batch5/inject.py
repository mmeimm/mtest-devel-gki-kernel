import pathlib
ged_h = pathlib.Path("kernel_device_modules-6.12/drivers/gpu/mediatek/ged/src/ged_ge.h")
assert "#define GE_ALLOC_STRUCT_NUM 22" in ged_h.read_text(), "GE_ALLOC_STRUCT_NUM != 22"
p = pathlib.Path("kernel_device_modules-6.12/drivers/gpu/mediatek/ged/src/ged_main.c")
t = p.read_text()
old = """\t\tint32_t inputBufferSize =
\t\t\t\tpsBridgePackageKM->i32InBufferSize;

\t\tif (GED_BRIDGE_COMMAND_GE_ALLOC ==
\t\t\t\tGED_GET_BRIDGE_ID(
\t\t\t\tpsBridgePackageKM->ui32FunctionID)) {
\t\t\tinputBufferSize = sizeof(int) +
\t\t\tsizeof(uint32_t) * GE_ALLOC_STRUCT_NUM;
\t\t\t// hardcode region_num = GE_ALLOC_STRUCT_NUM,
\t\t\t// need check input buffer size
\t\t\tif (psBridgePackageKM->i32InBufferSize <
\t\t\t\tinputBufferSize) {
\t\t\t\tGED_LOGE("Failed to region_num, it must be %d\\n",
\t\t\t\t\tGE_ALLOC_STRUCT_NUM);
\t\t\t\tgoto dispatch_exit;
\t\t\t}
\t\t}

\t\tpvIn = kmalloc(inputBufferSize, GFP_KERNEL);
\t\tif (pvIn == NULL)
\t\t\tgoto dispatch_exit;

\t\tif (ged_copy_from_user(pvIn,
\t\t\tpsBridgePackageKM->pvParamIn,
\t\t\tinputBufferSize) != 0) {
"""
new = """\t\tint32_t inputBufferSize =
\t\t\t\tpsBridgePackageKM->i32InBufferSize;
\t\tint32_t copyBufferSize = inputBufferSize;

\t\tif (GED_BRIDGE_COMMAND_GE_ALLOC ==
\t\t\t\tGED_GET_BRIDGE_ID(
\t\t\t\tpsBridgePackageKM->ui32FunctionID)) {
\t\t\tinputBufferSize = sizeof(int) +
\t\t\tsizeof(uint32_t) * GE_ALLOC_STRUCT_NUM;
\t\t\t/* rembrandt v8: stock HyperOS libged sends 18
\t\t\t * regions, this tree expects GE_ALLOC_STRUCT_NUM
\t\t\t * (22). Accept both: copy only what userspace
\t\t\t * sent into a zeroed 22-region buffer and pad
\t\t\t * the missing region sizes below, so
\t\t\t * ged_ge_alloc() (which forces 22) never reads
\t\t\t * past the user buffer or sees a 0 size. */
\t\t\tif (psBridgePackageKM->i32InBufferSize <
\t\t\t\t(int32_t)(sizeof(int) +
\t\t\t\tsizeof(uint32_t) * 18)) {
\t\t\t\tGED_LOGE("Failed to region_num, it must be %d\\n",
\t\t\t\t\tGE_ALLOC_STRUCT_NUM);
\t\t\t\tgoto dispatch_exit;
\t\t\t}
\t\t\tcopyBufferSize =
\t\t\t\tpsBridgePackageKM->i32InBufferSize <
\t\t\t\tinputBufferSize ?
\t\t\t\tpsBridgePackageKM->i32InBufferSize :
\t\t\t\tinputBufferSize;
\t\t}

\t\tpvIn = kzalloc(inputBufferSize, GFP_KERNEL);
\t\tif (pvIn == NULL)
\t\t\tgoto dispatch_exit;

\t\tif (ged_copy_from_user(pvIn,
\t\t\tpsBridgePackageKM->pvParamIn,
\t\t\tcopyBufferSize) != 0) {
"""
assert old in t, "ged_main GE_ALLOC block shape"
t = t.replace(old, new, 1)
anchor = """\t\t\tGED_LOGE("Failed to ged_copy_from_user\\n");
\t\t\tgoto dispatch_exit;
\t\t}
"""
pad = anchor + """
\t\tif (GED_BRIDGE_COMMAND_GE_ALLOC ==
\t\t\t\tGED_GET_BRIDGE_ID(
\t\t\t\tpsBridgePackageKM->ui32FunctionID) &&
\t\t\t\tcopyBufferSize < inputBufferSize) {
\t\t\tuint32_t *region_sizes =
\t\t\t\t(uint32_t *)((char *)pvIn + sizeof(int));
\t\t\tint i;

\t\t\tfor (i = (copyBufferSize - sizeof(int)) /
\t\t\t\t\tsizeof(uint32_t);
\t\t\t\t     i < GE_ALLOC_STRUCT_NUM; i++)
\t\t\t\tif (!region_sizes[i])
\t\t\t\t\tregion_sizes[i] = sizeof(uint32_t);
\t\t}
"""
assert anchor in t
t = t.replace(anchor, pad, 1)
p.write_text(t)
print("ged_main.c patched: GE_ALLOC accepts 18 or 22 regions")