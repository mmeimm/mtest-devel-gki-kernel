// SPDX-License-Identifier: GPL-2.0
/*
 * Copyright (c) 2019 MediaTek Inc.
 */

#include <linux/backlight.h>
#include <drm/drm_mipi_dsi.h>
#include <drm/drm_panel.h>
#include <drm/drm_modes.h>
#include <linux/delay.h>
#include <drm/drm_connector.h>
#include <drm/drm_device.h>

#include <linux/gpio/consumer.h>
#include <linux/regulator/consumer.h>

#include <video/mipi_display.h>
#include <video/of_videomode.h>
#include <video/videomode.h>

#include <linux/module.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>

#define CONFIG_MTK_PANEL_EXT
#if defined(CONFIG_MTK_PANEL_EXT)
#include "../mediatek/mediatek_v2/mtk_panel_ext.h"
#include "../mediatek/mediatek_v2/mtk_drm_graphics_base.h"
#include "../mediatek/mediatek_v2/mtk_log.h"
#endif
#include <linux/atomic.h>

/*
 * rembrandt 6.12 port (batch 3): the 5.10 Xiaomi mi_disp layer
 * (mi_panel_ext.h / mi_dsi_panel.h / uapi mi_disp.h) does not exist in
 * the 6.12 tree, and neither do the m11r round-corner pattern headers.
 * struct lcm / LCM_setting_table and the SPR/DOZE constants that the
 * retained code needs are defined locally below (same approach as the
 * in-tree 6.12 panel-l12a-42-02-0a-dsc-cmd.c).  The CONFIG_MI_DISP
 * feature functions (DC/GIR/SPR/WP/doze-brightness/ESD-restore, ~1100
 * lines) are dropped: 6.12 mtk_panel_funcs has no fields for them and
 * there is no mi_disp ioctl layer to call them.  lcm_panel_init() is
 * kept and hooked to .panel_init (see ext_funcs).  Round corner stays
 * off (round_corner_en defaults to 0) until the m11r pattern headers
 * are ported.
 */
#define SPR_1D_RENDERING	0
#define SPR_2D_RENDERING	1
#define DOZE_TO_NORMAL		0

struct lcm {
	struct device *dev;
	struct drm_panel panel;
	struct backlight_device *backlight;
	struct gpio_desc *reset_gpio;
	struct gpio_desc *dvdd_gpio;

	bool prepared;
	bool enabled;
	bool wqhd_en;
	bool dc_status;

	int error;
	const char *panel_info;
	int dynamic_fps;
	u32 doze_brightness_state;
	u32 max_brightness_clone;
	int gir_status;
	int spr_status;
	int crc_level;
};

struct LCM_setting_table {
	unsigned int cmd;
	unsigned char count;
	unsigned char para_list[130];
};

#define DATA_RATE		1360
#define MODE0_FPS		60
#define MODE1_FPS		120
#define MODE2_FPS		60
#define MODE3_FPS		120
#define MODE1_HFP		20
#define MODE1_HSA		2
#define MODE1_HBP		16
#define MODE1_VFP		54
#define MODE1_VSA		10
#define MODE1_VBP		10
#define HACT_WQHD		1440
#define VACT_WQHD		3200
#define HACT_FHDP		1080
#define VACT_FHDP		2400

#define MAX_BRIGHTNESS_CLONE 	16383
#define FPS_INIT_INDEX		12

static char bl_tb0[] = {0x51, 0x3, 0xff};
static const char *panel_name = "panel_name=dsi_m11r_38_0a_0a_dsc_cmd";
static atomic_t doze_enable = ATOMIC_INIT(0);
static int gDcThreshold = 450;
static bool gDcEnable = false;
static char oled_wp_cmdline[16] = {0};

#define lcm_dcs_write_seq(ctx, seq...) \
({\
	const u8 d[] = { seq };\
	BUILD_BUG_ON_MSG(ARRAY_SIZE(d) > 64, "DCS sequence too big for stack");\
	lcm_dcs_write(ctx, d, ARRAY_SIZE(d));\
})

#define lcm_dcs_write_seq_static(ctx, seq...) \
({\
	static const u8 d[] = { seq };\
	lcm_dcs_write(ctx, d, ARRAY_SIZE(d));\
})

static inline struct lcm *panel_to_lcm(struct drm_panel *panel)
{
	return container_of(panel, struct lcm, panel);
}

static void lcm_dcs_write(struct lcm *ctx, const void *data, size_t len)
{
	struct mipi_dsi_device *dsi = to_mipi_dsi_device(ctx->dev);
	ssize_t ret;
	char *addr;

	if (ctx->error < 0)
		return;

	addr = (char *)data;
	if ((int)*addr < 0xB0)
		ret = mipi_dsi_dcs_write_buffer(dsi, data, len);
	else
		ret = mipi_dsi_generic_write(dsi, data, len);
	if (ret < 0) {
		dev_err(ctx->dev, "error %zd writing seq: %ph\n", ret, data);
		ctx->error = ret;
	}
}

__attribute__((unused)) static int lcm_dcs_read(struct lcm *ctx, u8 cmd, void *data, size_t len)
{
	struct mipi_dsi_device *dsi = to_mipi_dsi_device(ctx->dev);
	ssize_t ret;

	if (ctx->error < 0)
		return 0;

	ret = mipi_dsi_dcs_read(dsi, cmd, data, len);
	if (ret < 0) {
		dev_err(ctx->dev, "error %d reading dcs seq:(%#x)\n", ret, cmd);
		ctx->error = ret;
	}

	return ret;
}


#ifdef PANEL_SUPPORT_READBACK
static void lcm_panel_get_data(struct lcm *ctx)
{
	u8 buffer[3] = {0};
	static int ret;

	if (ret == 0) {
		ret = lcm_dcs_read(ctx,  0x0A, buffer, 1);
		dev_info(ctx->dev, "return %d data(0x%08x) to dsi engine\n",
			 ret, buffer[0] | (buffer[1] << 8));
	}
}
#endif


//AMOLED 1.6V:DVDD_1P6,GPIO193
//AMOLED 1.8V:VDDI_1P8,VRF18_AIF
//AMOLED 3V:VCI_3P0,VIBR

static struct regulator *disp_vci;
static struct regulator *disp_vddi;


static int lcm_panel_vci_regulator_init(struct device *dev)
{
	static int vibr_regulator_inited;
	int ret = 0;

	if (vibr_regulator_inited)
		return ret;

	/* please only get regulator once in a driver */
	disp_vci = regulator_get(dev, "vibr");
	if (IS_ERR(disp_vci)) { /* handle return value */
		ret = PTR_ERR(disp_vci);
		pr_err("get disp_vci fail, error: %d\n", ret);
		return ret;
	}

	vibr_regulator_inited = 1;
	return ret; /* must be 0 */
}

static unsigned int vibr_start_up = 1;
static int lcm_panel_vci_enable(struct device *dev)
{
	int ret = 0;
	int retval = 0;
	int status = 0;

	pr_info("%s +\n",__func__);

	/* set voltage with min & max*/
	ret = regulator_set_voltage(disp_vci, 3000000, 3000000);
	if (ret < 0)
		pr_err("set voltage disp_vci fail, ret = %d\n", ret);
	retval |= ret;

	status = regulator_is_enabled(disp_vci);
	pr_info("%s regulator_is_enabled = %d, vibr_start_up = %d\n", __func__, status, vibr_start_up);
	if(!status || vibr_start_up){
		/* enable regulator */
		ret = regulator_enable(disp_vci);
		if (ret < 0)
			pr_err("enable regulator disp_vci fail, ret = %d\n", ret);
		vibr_start_up = 0;
		retval |= ret;
	}

	pr_info("%s -\n",__func__);
	return retval;
}

static int lcm_panel_vci_disable(struct device *dev)
{
	int ret = 0;
	int retval = 0;
	int status = 0;

	pr_info("%s +\n",__func__);

	status = regulator_is_enabled(disp_vci);
	pr_info("%s regulator_is_enabled = %d\n", __func__, status);
	if(status){
		ret = regulator_disable(disp_vci);
		if (ret < 0)
			pr_err("disable regulator disp_vci fail, ret = %d\n", ret);
	}
	retval |= ret;

	pr_info("%s -\n",__func__);

	return retval;
}

static int lcm_panel_vddi_regulator_init(struct device *dev)
{
	static int vrf18_regulator_inited;
	int ret = 0;

	if (vrf18_regulator_inited)
               return ret;

	/* please only get regulator once in a driver */
	disp_vddi = regulator_get(dev, "vrf18");
	if (IS_ERR(disp_vddi)) { /* handle return value */
		ret = PTR_ERR(disp_vddi);
		pr_err("get disp_vddi fail, error: %d\n", ret);
		return ret;
	}

	vrf18_regulator_inited = 1;
	return ret; /* must be 0 */
}

static unsigned int vrf18_start_up = 1;
static int lcm_panel_vddi_enable(struct device *dev)
{
	int ret = 0;
	int retval = 0;
	int status = 0;

	pr_info("%s +\n",__func__);

	/* set voltage with min & max*/
	ret = regulator_set_voltage(disp_vddi, 1800000, 1800000);
	if (ret < 0)
		pr_err("set voltage disp_vddi fail, ret = %d\n", ret);
	retval |= ret;

	status = regulator_is_enabled(disp_vddi);
	pr_info("%s regulator_is_enabled = %d, vrf18_start_up = %d\n", __func__, status, vrf18_start_up);
	if (!status || vrf18_start_up){
		/* enable regulator */
		ret = regulator_enable(disp_vddi);
		if (ret < 0)
			pr_err("enable regulator disp_vddi fail, ret = %d\n", ret);
		vrf18_start_up = 0;
		retval |= ret;
	}

	pr_info("%s -\n",__func__);
	return retval;
}

static int lcm_panel_vddi_disable(struct device *dev)
{
	int ret = 0;
	int retval = 0;
	int status = 0;

	pr_info("%s +\n",__func__);

	status = regulator_is_enabled(disp_vddi);
	pr_info("%s regulator_is_enabled = %d\n", __func__, status);
	if (status){
		ret = regulator_disable(disp_vddi);
		if (ret < 0)
			pr_err("disable regulator disp_vddi fail, ret = %d\n", ret);
	}

	retval |= ret;
	pr_info("%s -\n",__func__);

	return retval;
}

#define REGFLAG_DELAY       0xFFFC
#define REGFLAG_UDELAY  0xFFFB
#define REGFLAG_END_OF_TABLE    0xFFFD
#define REGFLAG_RESET_LOW   0xFFFE
#define REGFLAG_RESET_HIGH  0xFFFF

static struct LCM_setting_table init_setting_fhdp[] = {
	/* FHDP DSC setting */
	{0x9F, 02, {0xA5,0xA5}},
	{0x9D, 01, {0x01}},
	{0x9E, 120, {0x11, 0x00, 0x00, 0x89, 0x30, 0x80, 0x09, 0x60,
			0x04, 0x38, 0x00, 0x20, 0x02, 0x1C, 0x02, 0x1C,
			0x02, 0x00, 0x02, 0x0E, 0x00, 0x20, 0x03, 0x15,
			0x00, 0x07, 0x00, 0x0C, 0x03, 0x19, 0x03, 0x2E,
			0x18, 0x00, 0x10, 0xF0, 0x03, 0x0C, 0x20, 0x00,
			0x06, 0x0B, 0x0B, 0x33, 0x0E, 0x1C, 0x2A, 0x38,
			0x46, 0x54, 0x62, 0x69, 0x70, 0x77, 0x79, 0x7B,
			0x7D, 0x7E, 0x01, 0x02, 0x01, 0x00, 0x09, 0x40,
			0x09, 0xBE, 0x19, 0xFC, 0x19, 0xFA, 0x19, 0xF8,
			0x1A, 0x38, 0x1A, 0x78, 0x1A, 0xB6, 0x2A, 0xF6,
			0x2B, 0x34, 0x2B, 0x74, 0x3B, 0x74, 0x6B, 0xF4,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}},
	{0x11, 01, {0x00}},
	{REGFLAG_DELAY, 120, {} },
	/* common setting */
	{0x35, 01, {0x00}},
	/* page address set */
	{0x2A, 04, {0x00, 0x00, 0x05, 0x9F}},
	{0x2B, 04, {0x00, 0x00, 0x0c, 0x7F}},
	/* scaler setting FHDP */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xC3, 24, {0x4B, 0x00, 0x00, 0x00, 0xFF, 0xF5, 0xF7, 0xFA,
			0xFE, 0x00, 0x03, 0x09, 0x10, 0x18, 0x00, 0x21,
			0x2C, 0x37, 0x43, 0x00, 0x50, 0x5D, 0x6B, 0x79}},
	{0xF0, 02, {0xA5, 0xA5}},
	/* frequency select 60hz */
	{0xF0, 02, {0x5A, 0x5A}},
	{0x60, 01, {0x08}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* VLIN1 set 7.6V */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x0A, 0xB1}},
	{0xB1, 01, {0x38}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* FD Setting*/
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x0B, 0xB1}},
	{0xB1, 01, {0x40}},
	{0xF1, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	/* dimming setting */
	{0xF0, 02, {0x5A, 0x5A}},
	/* dimming speed setting */
	{0xB0, 03, {0x00, 0x0E, 0x94}},
	{0x94, 01, {0x08}},
	/* elvss dim setting */
	{0xB0, 03, {0x00, 0x0D, 0x94}},
	{0x94, 01, {0x60}},
	{0x53, 01, {0x28}},
	{0x51, 02, {0x00, 0x00}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* FFC setting */
	{0xFC, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x2A, 0xC5}},
	{0xC5, 28, {0x11, 0x10, 0x50, 0x05, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C}},
	{0xFC, 02, {0xA5, 0xA5}},

	/* Err_flag setting */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x4C, 0xF4}},
	{0xF4, 01, {0xF0}},
	{0xE5, 01, {0x15}},
	{0xED, 03, {0x45, 0x4D, 0x60}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* flat dimming */
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x57, 0x92}},
	{0x92, 0x01, {0x0F}},
	{0xF0, 0x02, {0xA5, 0xA5}},

	{0x29, 01, {0x00}},
	{0x9F, 02, {0x5A,0x5A}},

	/* TE fixed */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x01, 0xBD}},
	{0xBD, 01, {0x83}},
	{0xB0, 03, {0x00, 0x2D, 0xBD}},
	{0xBD, 01, {0x04}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table init_setting_wqhd[] = {
	/* WQHD DSC setting */
	{0x9F, 02, {0xA5,0xA5}},
	{0x9D, 01, {0x01}},
	{0x9E, 120, {0x11, 0x00, 0x00, 0x89, 0x30, 0x80, 0x0C, 0x80,
			0x05, 0xA0, 0x00, 0x19, 0x02, 0xD0, 0x02, 0xD0,
			0x02, 0x00, 0x02, 0x68, 0x00, 0x20, 0x02, 0xBE,
			0x00, 0x0A, 0x00, 0x0C, 0x04, 0x00, 0x03, 0x0D,
			0x18, 0x00, 0x10, 0xF0, 0x03, 0x0C, 0x20, 0x00,
			0x06, 0x0B, 0x0B, 0x33, 0x0E, 0x1C, 0x2A, 0x38,
			0x46, 0x54, 0x62, 0x69, 0x70, 0x77, 0x79, 0x7B,
			0x7D, 0x7E, 0x01, 0x02, 0x01, 0x00, 0x09, 0x40,
			0x09, 0xBE, 0x19, 0xFC, 0x19, 0xFA, 0x19, 0xF8,
			0x1A, 0x38, 0x1A, 0x78, 0x1A, 0xB6, 0x2A, 0xF6,
			0x2B, 0x34, 0x2B, 0x74, 0x3B, 0x74, 0x6B, 0xF4,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}},
	{0x11, 01, {0x00}},
	{REGFLAG_DELAY, 120, {} },
	/* common setting */
	{0x35, 01, {0x00}},
	/* page address set */
	{0x2A, 04, {0x00, 0x00, 0x05, 0x9F}},
	{0x2B, 04, {0x00, 0x00, 0x0c, 0x7F}},
	/* scaler setting WQHD */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xC3, 01, {0x4C}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* frequency select 60hz */
	{0xF0, 02, {0x5A, 0x5A}},
	{0x60, 01, {0x08}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* VLIN1 set 7.6V */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x0A, 0xB1}},
	{0xB1, 01, {0x38}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* FD Setting*/
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x0B, 0xB1}},
	{0xB1, 01, {0x40}},
	{0xF1, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	/* dimming setting */
	{0xF0, 02, {0x5A, 0x5A}},
	/* dimming speed setting */
	{0xB0, 03, {0x00, 0x0E, 0x94}},
	{0x94, 01, {0x08}},
	/* elvss dim setting */
	{0xB0, 03, {0x00, 0x0D, 0x94}},
	{0x94, 01, {0x60}},
	{0x53, 01, {0x28}},
	{0x51, 02, {0x00, 0x00}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* FFC setting */
	{0xFC, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x2A, 0xC5}},
	{0xC5, 28, {0x11, 0x10, 0x50, 0x05, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C, 0x47, 0x4B, 0x46, 0x5A,
			0x4D, 0x9A, 0x4C, 0x0C}},
	{0xFC, 02, {0xA5, 0xA5}},

	/* Err_flag setting */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x4C, 0xF4}},
	{0xF4, 01, {0xF0}},
	{0xE5, 01, {0x15}},
	{0xED, 03, {0x45, 0x4D, 0x60}},
	{0xF0, 02, {0xA5, 0xA5}},

	/* flat dimming */
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x57, 0x92}},
	{0x92, 0x01, {0x0F}},
	{0xF0, 0x02, {0xA5, 0xA5}},

	{0x29, 01, {0x00}},
	{0x9F, 02, {0x5A,0x5A}},

	/* TE fixed */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x01, 0xBD}},
	{0xBD, 01, {0x83}},
	{0xB0, 03, {0x00, 0x2D, 0xBD}},
	{0xBD, 01, {0x04}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table init_setting_gir_on[] = {
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x52, 0x92}},
	{0x92, 0x01, {0x21}},
	{0xF7, 0x01, {0x0F}},
	{0xF0, 0x02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table init_setting_gir_off[] = {
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x52, 0x92}},
	{0x92, 0x01, {0x01}},
	{0xF7, 0x01, {0x0F}},
	{0xF0, 0x02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table init_setting_spr_1d[] = {
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x1D, 0x92}},
	{0x92, 0x01, {0x71}},
	{0xF0, 0x02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table init_setting_spr_2d[] = {
	{0xF0, 0x02, {0x5A, 0x5A}},
	{0xB0, 0x03, {0x01, 0x1D, 0x92}},
	{0x92, 0x01, {0x70}},
	{0xF0, 0x02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static void push_table(struct lcm *ctx, struct LCM_setting_table *table, unsigned int count)
{
	unsigned int i,j;
	unsigned char temp[255] = {0};
	for (i = 0; i < count; i++) {
		unsigned cmd;
		cmd = table[i].cmd;
		memset(temp, 0, sizeof(temp));
		switch (cmd) {
			case REGFLAG_DELAY:
				if (table[i].count <= 10)
					msleep(table[i].count);
				else
					msleep(table[i].count);
				break;
			case REGFLAG_END_OF_TABLE:
				break;
			default:
				temp[0] = cmd;
				for (j = 0; j < table[i].count; j++) {
					temp[j+1] = table[i].para_list[j];
				}
				lcm_dcs_write(ctx, temp, table[i].count+1);
		}
	}
}

static int lcm_disable(struct drm_panel *panel)
{
	struct lcm *ctx = panel_to_lcm(panel);

	if (!ctx->enabled)
		return 0;

	if (ctx->backlight) {
		ctx->backlight->props.power = FB_BLANK_POWERDOWN;
		backlight_update_status(ctx->backlight);
	}

	ctx->enabled = false;

	return 0;
}

static int lcm_unprepare(struct drm_panel *panel)
{
	struct lcm *ctx = panel_to_lcm(panel);

	pr_info("%s\n", __func__);
	if (!ctx->prepared)
		return 0;

	lcm_dcs_write_seq_static(ctx, 0x9F, 0xA5, 0xA5);
	lcm_dcs_write_seq_static(ctx, 0x28);
	msleep(50);
	lcm_dcs_write_seq_static(ctx, 0x10);
	msleep(150);

	ctx->error = 0;
	ctx->prepared = false;
	ctx->crc_level = 0;

	ctx->reset_gpio =
		devm_gpiod_get(ctx->dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset_gpio)) {
		dev_err(ctx->dev, "%s: cannot get reset_gpio %ld\n",
			__func__, PTR_ERR(ctx->reset_gpio));
		return PTR_ERR(ctx->reset_gpio);
	}
	gpiod_set_value(ctx->reset_gpio, 0);
	devm_gpiod_put(ctx->dev, ctx->reset_gpio);


	udelay(1000);

	ctx->dvdd_gpio = devm_gpiod_get_index(ctx->dev,
		"dvdd", 0, GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->dvdd_gpio)) {
		dev_err(ctx->dev, "%s: cannot get dvdd gpio %ld\n",
			__func__, PTR_ERR(ctx->dvdd_gpio));
		return PTR_ERR(ctx->dvdd_gpio);
	}
	gpiod_set_value(ctx->dvdd_gpio, 0);
	devm_gpiod_put(ctx->dev, ctx->dvdd_gpio);

	udelay(2000);
	lcm_panel_vci_disable(ctx->dev);
	udelay(2000);

	/* 6.12: no panel_poweroff hook, so drop vddi here instead of
	 * deferring it (5.10 deferred it to ext_funcs.panel_poweroff
	 * when CONFIG_DRM_PANEL_M11R_38_0A_0A_DSC_CMD was enabled). */
	lcm_panel_vddi_disable(ctx->dev);
	udelay(2000);

	atomic_set(&doze_enable, 0);
	return 0;
}

static bool lcm_panel_is_p0()
{
	return false;
}

static int lcm_prepare(struct drm_panel *panel)
{
	struct lcm *ctx = panel_to_lcm(panel);
	int ret;

	pr_info("%s\n", __func__);
	if (ctx->prepared)
		return 0;

	lcm_panel_vddi_enable(ctx->dev);
	udelay(5 * 1000);

	ctx->dvdd_gpio = devm_gpiod_get_index(ctx->dev,
		"dvdd", 0, GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->dvdd_gpio)) {
		dev_err(ctx->dev, "%s: cannot get dvdd gpio %ld\n",
			__func__, PTR_ERR(ctx->dvdd_gpio));
		return PTR_ERR(ctx->dvdd_gpio);
	}
	gpiod_set_value(ctx->dvdd_gpio, 1);
	devm_gpiod_put(ctx->dev, ctx->dvdd_gpio);
	udelay(5 * 1000);

	lcm_panel_vci_enable(ctx->dev);

	ctx->reset_gpio =
		devm_gpiod_get(ctx->dev, "reset", GPIOD_OUT_LOW);
	if (IS_ERR(ctx->reset_gpio)) {
		dev_err(ctx->dev, "%s: cannot get reset_gpio %ld\n",
			__func__, PTR_ERR(ctx->reset_gpio));
		return -1;
	}
	gpiod_set_value(ctx->reset_gpio, 0);
	udelay(10 * 1000);
	gpiod_set_value(ctx->reset_gpio, 1);
	udelay(1 * 1000);
	gpiod_set_value(ctx->reset_gpio, 0);
	udelay(10 * 1000);
	gpiod_set_value(ctx->reset_gpio, 1);
	udelay(10 * 1000);
	devm_gpiod_put(ctx->dev, ctx->reset_gpio);
	//lcm_panel_init(ctx);

	ret = ctx->error;
	if (ret < 0)
		lcm_unprepare(panel);

#if defined(CONFIG_MTK_PANEL_EXT)
	mtk_panel_tch_rst(panel);
#endif
#ifdef PANEL_SUPPORT_READBACK
	lcm_panel_get_data(ctx);
#endif

	return ret;
}

static int lcm_enable(struct drm_panel *panel)
{
	struct lcm *ctx = panel_to_lcm(panel);

	pr_info("%s: +\n", __func__);

	if (ctx->enabled) {
		pr_info("%s: panel has been enabled, nothing to do!\n", __func__);
		goto err;
	}

	if (ctx->backlight) {
		ctx->backlight->props.power = FB_BLANK_UNBLANK;
		backlight_update_status(ctx->backlight);
	}

	ctx->enabled = true;
err:
	pr_info("%s: -\n", __func__);
	return 0;
}

static const struct drm_display_mode default_mode = {
	.clock = 288750,
	.hdisplay = HACT_WQHD,
	.hsync_start = HACT_WQHD + MODE1_HFP,
	.hsync_end = HACT_WQHD + MODE1_HFP + MODE1_HSA,
	.htotal = HACT_WQHD + MODE1_HFP + MODE1_HSA + MODE1_HBP,
	.vdisplay = VACT_WQHD,
	.vsync_start = VACT_WQHD + MODE1_VFP,
	.vsync_end = VACT_WQHD + MODE1_VFP + MODE1_VSA,
	.vtotal = VACT_WQHD + MODE1_VFP + MODE1_VSA + MODE1_VBP,
};

static const struct drm_display_mode performence_mode = {
	.clock = 582000,
	.hdisplay = HACT_WQHD,
	.hsync_start = HACT_WQHD + MODE1_HFP,
	.hsync_end = HACT_WQHD + MODE1_HFP + MODE1_HSA,
	.htotal = HACT_WQHD + MODE1_HFP + MODE1_HSA + MODE1_HBP,
	.vdisplay = VACT_WQHD,
	.vsync_start = VACT_WQHD + MODE1_VFP,
	.vsync_end = VACT_WQHD + MODE1_VFP + MODE1_VSA,
	.vtotal = VACT_WQHD + MODE1_VFP + MODE1_VSA + MODE1_VBP,
};

static const struct drm_display_mode default_mode_fhdp = {
	.clock = 166300,
	.hdisplay = HACT_FHDP,
	.hsync_start = HACT_FHDP + MODE1_HFP,
	.hsync_end = HACT_FHDP + MODE1_HFP + MODE1_HSA,
	.htotal = HACT_FHDP + MODE1_HFP + MODE1_HSA + MODE1_HBP,
	.vdisplay = VACT_FHDP,
	.vsync_start = VACT_FHDP + MODE1_VFP,
	.vsync_end = VACT_FHDP + MODE1_VFP + MODE1_VSA,
	.vtotal = VACT_FHDP + MODE1_VFP + MODE1_VSA + MODE1_VBP,
};

static const struct drm_display_mode performence_mode_fhdp = {
	.clock = 332600,
	.hdisplay = HACT_FHDP,
	.hsync_start = HACT_FHDP + MODE1_HFP,
	.hsync_end = HACT_FHDP + MODE1_HFP + MODE1_HSA,
	.htotal = HACT_FHDP + MODE1_HFP + MODE1_HSA + MODE1_HBP,
	.vdisplay = VACT_FHDP,
	.vsync_start = VACT_FHDP + MODE1_VFP,
	.vsync_end = VACT_FHDP + MODE1_VFP + MODE1_VSA,
	.vtotal = VACT_FHDP + MODE1_VFP + MODE1_VSA + MODE1_VBP,
};

#if defined(CONFIG_MTK_PANEL_EXT)
static struct mtk_panel_params ext_params = {
	.pll_clk = 680,
	.cust_esd_check = 0,
	.esd_check_enable = 0,
	.lcm_esd_check_table[0] = {
		.cmd = 0x0a,
		.count = 1,
		.para_list[0] = 0x1c,
	},
	.lcm_color_mode = MTK_DRM_COLOR_MODE_DISPLAY_P3,
	.physical_width_um = 69552,
	.physical_height_um = 154560,
	.cmd_null_pkt_en = 1,
	.cmd_null_pkt_len = 1300,
	.output_mode = MTK_PANEL_DSC_SINGLE_PORT,
	.dsc_params = {
		.enable = 1,
		.ver = 17,
		.slice_mode = 1,
		.rgb_swap = 0,
		.dsc_cfg = 34,
		.rct_on = 1,
		.bit_per_channel = 8,
		.dsc_line_buf_depth = 9,
		.bp_enable = 1,
		.bit_per_pixel = 128,
		.pic_height = 3200,
		.pic_width = 1440,
		.slice_height = 25,
		.slice_width = 720,
		.chunk_size = 720,
		.xmit_delay = 512,
		.dec_delay = 616,
		.scale_value = 32,
		.increment_interval = 702,
		.decrement_interval = 10,
		.line_bpg_offset = 12,
		.nfl_bpg_offset = 1024,
		.slice_bpg_offset = 781,
		.initial_offset = 6144,
		.final_offset = 4336,
		.flatness_minqp = 3,
		.flatness_maxqp = 12,
		.rc_model_size = 8192,
		.rc_edge_factor = 6,
		.rc_quant_incr_limit0 = 11,
		.rc_quant_incr_limit1 = 11,
		.rc_tgt_offset_hi = 3,
		.rc_tgt_offset_lo = 3,
		},
	.data_rate = DATA_RATE,
};

static struct mtk_panel_params ext_params_120hz = {
	.pll_clk = 680,
	.cust_esd_check = 0,
	.esd_check_enable = 0,
	.lcm_esd_check_table[0] = {
		.cmd = 0x0a,
		.count = 1,
		.para_list[0] = 0x1c,
	},
	.lcm_color_mode = MTK_DRM_COLOR_MODE_DISPLAY_P3,
	.physical_width_um = 69552,
	.physical_height_um = 154560,
	.cmd_null_pkt_en = 1,
	.cmd_null_pkt_len = 90,
	.output_mode = MTK_PANEL_DSC_SINGLE_PORT,
	.dsc_params = {
		.enable = 1,
		.ver = 17,
		.slice_mode = 1,
		.rgb_swap = 0,
		.dsc_cfg = 34,
		.rct_on = 1,
		.bit_per_channel = 8,
		.dsc_line_buf_depth = 9,
		.bp_enable = 1,
		.bit_per_pixel = 128,
		.pic_height = 3200,
		.pic_width = 1440,
		.slice_height = 25,
		.slice_width = 720,
		.chunk_size = 720,
		.xmit_delay = 512,
		.dec_delay = 616,
		.scale_value = 32,
		.increment_interval = 702,
		.decrement_interval = 10,
		.line_bpg_offset = 12,
		.nfl_bpg_offset = 1024,
		.slice_bpg_offset = 781,
		.initial_offset = 6144,
		.final_offset = 4336,
		.flatness_minqp = 3,
		.flatness_maxqp = 12,
		.rc_model_size = 8192,
		.rc_edge_factor = 6,
		.rc_quant_incr_limit0 = 11,
		.rc_quant_incr_limit1 = 11,
		.rc_tgt_offset_hi = 3,
		.rc_tgt_offset_lo = 3,
		},
	.data_rate = DATA_RATE,
};

static struct mtk_panel_params ext_params_fhdp = {
	.pll_clk = 680,
	.cust_esd_check = 0,
	.esd_check_enable = 0,
	.lcm_esd_check_table[0] = {
		.cmd = 0x0a,
		.count = 1,
		.para_list[0] = 0x1c,
	},
	.lcm_color_mode = MTK_DRM_COLOR_MODE_DISPLAY_P3,
	.physical_width_um = 69552,
	.physical_height_um = 154560,
	.cmd_null_pkt_en = 1,
	.cmd_null_pkt_len = 1562,
	.output_mode = MTK_PANEL_DSC_SINGLE_PORT,
	.dsc_params = {
		.enable = 1,
		.ver = 17,
		.slice_mode = 1,
		.rgb_swap = 0,
		.dsc_cfg = 34,
		.rct_on = 1,
		.bit_per_channel = 8,
		.dsc_line_buf_depth = 9,
		.bp_enable = 1,
		.bit_per_pixel = 128,
		.pic_height = 2400,
		.pic_width = 1080,
		.slice_height = 32,
		.slice_width = 540,
		.chunk_size = 540,
		.xmit_delay = 512,
		.dec_delay = 526,
		.scale_value = 32,
		.increment_interval = 789,
		.decrement_interval = 7,
		.line_bpg_offset = 12,
		.nfl_bpg_offset = 793,
		.slice_bpg_offset = 814,
		.initial_offset = 6144,
		.final_offset = 4336,
		.flatness_minqp = 3,
		.flatness_maxqp = 12,
		.rc_model_size = 8192,
		.rc_edge_factor = 6,
		.rc_quant_incr_limit0 = 11,
		.rc_quant_incr_limit1 = 11,
		.rc_tgt_offset_hi = 3,
		.rc_tgt_offset_lo = 3,
		},
	.data_rate = DATA_RATE,
};

static struct mtk_panel_params ext_params_120hz_fhdp = {
	.pll_clk = 680,
	.cust_esd_check = 0,
	.esd_check_enable = 0,
	.lcm_esd_check_table[0] = {
		.cmd = 0x0a,
		.count = 1,
		.para_list[0] = 0x1c,
	},
	.lcm_color_mode = MTK_DRM_COLOR_MODE_DISPLAY_P3,
	.physical_width_um = 69552,
	.physical_height_um = 154560,
	.cmd_null_pkt_en = 1,
	.cmd_null_pkt_len = 962,
	.output_mode = MTK_PANEL_DSC_SINGLE_PORT,
	.dsc_params = {
		.enable = 1,
		.ver = 17,
		.slice_mode = 1,
		.rgb_swap = 0,
		.dsc_cfg = 34,
		.rct_on = 1,
		.bit_per_channel = 8,
		.dsc_line_buf_depth = 9,
		.bp_enable = 1,
		.bit_per_pixel = 128,
		.pic_height = 2400,
		.pic_width = 1080,
		.slice_height = 32,
		.slice_width = 540,
		.chunk_size = 540,
		.xmit_delay = 512,
		.dec_delay = 526,
		.scale_value = 32,
		.increment_interval = 789,
		.decrement_interval = 7,
		.line_bpg_offset = 12,
		.nfl_bpg_offset = 793,
		.slice_bpg_offset = 814,
		.initial_offset = 6144,
		.final_offset = 4336,
		.flatness_minqp = 3,
		.flatness_maxqp = 12,
		.rc_model_size = 8192,
		.rc_edge_factor = 6,
		.rc_quant_incr_limit0 = 11,
		.rc_quant_incr_limit1 = 11,
		.rc_tgt_offset_hi = 3,
		.rc_tgt_offset_lo = 3,
		},
	.data_rate = DATA_RATE,
};

struct drm_display_mode *get_mode_by_id(struct drm_connector *connector,
	unsigned int mode)
{
	struct drm_display_mode *m;
	unsigned int i = 0;

	list_for_each_entry(m, &connector->modes, head) {
		if (i == mode)
			return m;
		i++;
	}
	return NULL;
}

static int mtk_panel_ext_param_get(struct drm_panel *panel,
	struct drm_connector *connector,
	struct mtk_panel_params **ext_param,
	unsigned int mode)
{
	int ret = 0;

	if (mode == 0)
		*ext_param = &ext_params;
	else if (mode == 1)
		*ext_param = &ext_params_120hz;
	else if (mode == 2)
		*ext_param = &ext_params_120hz_fhdp;
	else if (mode == 3)
		*ext_param = &ext_params_fhdp;
	else
		ret = 1;

	return ret;
}

static int mtk_panel_ext_param_set(struct drm_panel *panel,
			struct drm_connector *connector, unsigned int mode)
{
	struct mtk_panel_ext *ext = find_panel_ext(panel);
	int ret = 0;
	struct drm_display_mode *m = get_mode_by_id(connector, mode);
	pr_info("%s thh drm_mode_vrefresh = %d, m->hdisplay = %d\n",
		__func__, drm_mode_vrefresh(m), m->hdisplay);

	if (drm_mode_vrefresh(m) == MODE0_FPS && m->hdisplay == HACT_WQHD)
		ext->params = &ext_params;
	else if (drm_mode_vrefresh(m) == MODE1_FPS && m->hdisplay == HACT_WQHD)
		ext->params = &ext_params_120hz;
	else if (drm_mode_vrefresh(m) == MODE2_FPS && m->hdisplay == HACT_FHDP)
		ext->params = &ext_params_fhdp;
	else if (drm_mode_vrefresh(m) == MODE3_FPS && m->hdisplay == HACT_FHDP)
		ext->params = &ext_params_120hz_fhdp;
	else
		ret = 1;

	return ret;
}

static int panel_ext_reset(struct drm_panel *panel, int on)
{
	struct lcm *ctx = panel_to_lcm(panel);

	ctx->reset_gpio =
		devm_gpiod_get(ctx->dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset_gpio)) {
		dev_err(ctx->dev, "%s: cannot get reset_gpio %ld\n",
			__func__, PTR_ERR(ctx->reset_gpio));
		return PTR_ERR(ctx->reset_gpio);
	}
	gpiod_set_value(ctx->reset_gpio, on);
	devm_gpiod_put(ctx->dev, ctx->reset_gpio);

	return 0;
}

static int lcm_setbacklight_cmdq(void *dsi, dcs_write_gce cb,
	void *handle, unsigned int level)
{
	char bl_tb[] = {0x51, 0x07, 0xff};

	/* 6.12: struct mtk_dsi is opaque (was defined by mi_dsi_panel.h);
	 * ctx was only used for the NULL check, drop the deref. */
	if (level) {
		bl_tb0[1] = (level >> 8) & 0xFF;
		bl_tb0[2] = level & 0xFF;
	}

	if (gDcEnable && level && level < gDcThreshold)
		level = gDcThreshold;

	bl_tb[1] = (level >> 8) & 0xFF;
	bl_tb[2] = level & 0xFF;
	if (!cb)
		return -1;
	if (atomic_read(&doze_enable)) {
		pr_info("%s: Return it when aod on, %d %d %d!\n", __func__, level, bl_tb[1], bl_tb[2]);
		return 0;
	}
	pr_info("%s %d %d %d\n", __func__, level, bl_tb[1], bl_tb[2]);
	cb(dsi, handle, bl_tb, ARRAY_SIZE(bl_tb));
	return 0;
}

static struct LCM_setting_table mode_120hz_setting[] = {
	/* frequency select 120hz */
	{0x9F, 02, {0xA5, 0xA5}},
	{0xF0, 02, {0x5A, 0x5A}},
	{0x60, 01, {0x00}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{0x9F, 02, {0x5A, 0x5A}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table mode_60hz_setting[] = {
	/* frequency select 60hz */
	{0x9F, 02, {0xA5, 0xA5}},
	{0xF0, 02, {0x5A, 0x5A}},
	{0x60, 01, {0x08}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{0x9F, 02, {0x5A, 0x5A}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table mode_wqhd_setting[] = {
	/* WQHD DSC setting */
	{0x9F, 02, {0xA5,0xA5}},
	{0x9D, 01, {0x01}},
	{0x9E, 120, {0x11, 0x00, 0x00, 0x89, 0x30, 0x80, 0x0C, 0x80,
			0x05, 0xA0, 0x00, 0x19, 0x02, 0xD0, 0x02, 0xD0,
			0x02, 0x00, 0x02, 0x68, 0x00, 0x20, 0x02, 0xBE,
			0x00, 0x0A, 0x00, 0x0C, 0x04, 0x00, 0x03, 0x0D,
			0x18, 0x00, 0x10, 0xF0, 0x03, 0x0C, 0x20, 0x00,
			0x06, 0x0B, 0x0B, 0x33, 0x0E, 0x1C, 0x2A, 0x38,
			0x46, 0x54, 0x62, 0x69, 0x70, 0x77, 0x79, 0x7B,
			0x7D, 0x7E, 0x01, 0x02, 0x01, 0x00, 0x09, 0x40,
			0x09, 0xBE, 0x19, 0xFC, 0x19, 0xFA, 0x19, 0xF8,
			0x1A, 0x38, 0x1A, 0x78, 0x1A, 0xB6, 0x2A, 0xF6,
			0x2B, 0x34, 0x2B, 0x74, 0x3B, 0x74, 0x6B, 0xF4,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}},
	{0x9F, 02, {0x5A,0x5A}},
	/* scaler setting WQHD */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xC3, 01, {0x4C}},
	{0xF0, 02, {0xA5, 0xA5}},
	/* TE fixed */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x01, 0xBD}},
	{0xBD, 01, {0x83}},
	{0xB0, 03, {0x00, 0x2D, 0xBD}},
	{0xBD, 01, {0x04}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static struct LCM_setting_table mode_fhdp_setting[] = {
	/* FHDP DSC setting */
	{0x9F, 02, {0xA5,0xA5}},
	{0x9D, 01, {0x01}},
	{0x9E, 120, {0x11, 0x00, 0x00, 0x89, 0x30, 0x80, 0x09, 0x60,
			0x04, 0x38, 0x00, 0x20, 0x02, 0x1C, 0x02, 0x1C,
			0x02, 0x00, 0x02, 0x0E, 0x00, 0x20, 0x03, 0x15,
			0x00, 0x07, 0x00, 0x0C, 0x03, 0x19, 0x03, 0x2E,
			0x18, 0x00, 0x10, 0xF0, 0x03, 0x0C, 0x20, 0x00,
			0x06, 0x0B, 0x0B, 0x33, 0x0E, 0x1C, 0x2A, 0x38,
			0x46, 0x54, 0x62, 0x69, 0x70, 0x77, 0x79, 0x7B,
			0x7D, 0x7E, 0x01, 0x02, 0x01, 0x00, 0x09, 0x40,
			0x09, 0xBE, 0x19, 0xFC, 0x19, 0xFA, 0x19, 0xF8,
			0x1A, 0x38, 0x1A, 0x78, 0x1A, 0xB6, 0x2A, 0xF6,
			0x2B, 0x34, 0x2B, 0x74, 0x3B, 0x74, 0x6B, 0xF4,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
			0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}},
	{0x9F, 02, {0x5A,0x5A}},
	/* scaler setting FHDP */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xC3, 24, {0x4B, 0x00, 0x00, 0x00, 0xFF, 0xF5, 0xF7, 0xFA,
			0xFE, 0x00, 0x03, 0x09, 0x10, 0x18, 0x00, 0x21,
			0x2C, 0x37, 0x43, 0x00, 0x50, 0x5D, 0x6B, 0x79}},
	{0xF0, 02, {0xA5, 0xA5}},
	/* TE fixed */
	{0xF0, 02, {0x5A, 0x5A}},
	{0xB0, 03, {0x00, 0x01, 0xBD}},
	{0xBD, 01, {0x83}},
	{0xB0, 03, {0x00, 0x2D, 0xBD}},
	{0xBD, 01, {0x04}},
	{0xF7, 01, {0x0F}},
	{0xF0, 02, {0xA5, 0xA5}},
	{REGFLAG_END_OF_TABLE, 0x00, {}}
};

static void mode_switch_to_120(struct drm_panel *panel,
	enum MTK_PANEL_MODE_SWITCH_STAGE stage)
{
	struct lcm *ctx = panel_to_lcm(panel);
	pr_info("%s state = %d\n", __func__, stage);
	if (stage == BEFORE_DSI_POWERDOWN) {
		push_table(ctx, mode_120hz_setting,
			sizeof(mode_120hz_setting) / sizeof(struct LCM_setting_table));
		ctx->dynamic_fps = 120;
	}
}

static void mode_switch_to_60(struct drm_panel *panel,
	enum MTK_PANEL_MODE_SWITCH_STAGE stage)
{
	struct lcm *ctx = panel_to_lcm(panel);
	pr_info("%s state = %d\n", __func__, stage);
	if (stage == BEFORE_DSI_POWERDOWN) {
		push_table(ctx, mode_60hz_setting,
			sizeof(mode_60hz_setting) / sizeof(struct LCM_setting_table));
		ctx->dynamic_fps = 60;
	}
}

static void mode_switch_to_wqhd(struct drm_panel *panel,
	enum MTK_PANEL_MODE_SWITCH_STAGE stage)
{
	struct lcm *ctx = panel_to_lcm(panel);
	pr_info("%s state = %d\n", __func__, stage);
	if (stage == BEFORE_DSI_POWERDOWN) {
		push_table(ctx, mode_wqhd_setting,
			sizeof(mode_wqhd_setting) / sizeof(struct LCM_setting_table));
	}
	ctx->wqhd_en = true;
}

static void mode_switch_to_fhdp(struct drm_panel *panel,
	enum MTK_PANEL_MODE_SWITCH_STAGE stage)
{
	struct lcm *ctx = panel_to_lcm(panel);
	pr_info("%s state = %d\n", __func__, stage);
	if (stage == BEFORE_DSI_POWERDOWN) {
		push_table(ctx, mode_fhdp_setting,
			sizeof(mode_fhdp_setting) / sizeof(struct LCM_setting_table));
	}
	ctx->wqhd_en = false;
}

static int mode_switch(struct drm_panel *panel,
		struct drm_connector *connector, unsigned int cur_mode,
		unsigned int dst_mode, enum MTK_PANEL_MODE_SWITCH_STAGE stage)
{
	int ret = 0;
	int ret1 = 0;
	int ret2 = 0;
	bool isFpsChange = false;
	bool isResChange = false;
	struct drm_display_mode *m_dst = get_mode_by_id(connector, dst_mode);
	struct drm_display_mode *m_cur = get_mode_by_id(connector, cur_mode);

	if (cur_mode == dst_mode)
		return ret;

	isFpsChange = drm_mode_vrefresh(m_dst) == drm_mode_vrefresh(m_cur)? false: true;
	isResChange = m_dst->vdisplay == m_cur->vdisplay? false: true;

	pr_info("%s isFpsChange = %d, isResChange = %d\n", __func__, isFpsChange, isResChange);
	pr_info("%s dst_mode vrefresh = %d, vdisplay = %d, vdisplay = %d\n",
		__func__, drm_mode_vrefresh(m_dst), m_dst->vdisplay, m_dst->hdisplay);
	pr_info("%s cur_mode vrefresh = %d, vdisplay = %d, vdisplay = %d\n",
		__func__, drm_mode_vrefresh(m_cur), m_cur->vdisplay, m_cur->hdisplay);

	if (isFpsChange) {
		if (drm_mode_vrefresh(m_dst) == MODE0_FPS)
			mode_switch_to_60(panel, stage);
		else if (drm_mode_vrefresh(m_dst) == MODE1_FPS)
			mode_switch_to_120(panel, stage);
		else
			ret1 = 1;
	}

	if (isResChange) {
		if (m_dst->hdisplay == HACT_WQHD && m_dst->vdisplay == VACT_WQHD)
			mode_switch_to_wqhd(panel, stage);
		else if (m_dst->hdisplay == HACT_FHDP && m_dst->vdisplay == VACT_FHDP)
			mode_switch_to_fhdp(panel, stage);
		else
			ret2 = 1;
	}
	ret = ret1 || ret2;

	return ret;
}

static void lcm_panel_init(struct drm_panel *panel)
{
	struct lcm *ctx = panel_to_lcm(panel);

	pr_info("%s: +\n", __func__);
	if (ctx->prepared) {
		pr_info("%s: panel has been prepared, nothing to do!\n", __func__);
		goto err;
	}

	if (ctx->dynamic_fps == 120) {
		if (init_setting_wqhd[FPS_INIT_INDEX].cmd == 0x60)
			init_setting_wqhd[FPS_INIT_INDEX].para_list[0] = 0x00;
		if (init_setting_fhdp[FPS_INIT_INDEX].cmd == 0x60)
			init_setting_fhdp[FPS_INIT_INDEX].para_list[0] = 0x00;
	} else if (ctx->dynamic_fps == 60) {
		if (init_setting_wqhd[FPS_INIT_INDEX].cmd == 0x60)
			init_setting_wqhd[FPS_INIT_INDEX].para_list[0] = 0x08;
		if (init_setting_fhdp[FPS_INIT_INDEX].cmd == 0x60)
			init_setting_fhdp[FPS_INIT_INDEX].para_list[0] = 0x08;
	}

	if (ctx->wqhd_en)
		push_table(ctx, init_setting_wqhd, sizeof(init_setting_wqhd) / sizeof(struct LCM_setting_table));
	else
		push_table(ctx, init_setting_fhdp, sizeof(init_setting_fhdp) / sizeof(struct LCM_setting_table));

	if (ctx->gir_status) {
		push_table(ctx, init_setting_gir_on,
				sizeof(init_setting_gir_on) / sizeof(struct LCM_setting_table));
	} else {
		push_table(ctx, init_setting_gir_off,
				sizeof(init_setting_gir_off) / sizeof(struct LCM_setting_table));
	}

	switch (ctx->spr_status) {
		case SPR_1D_RENDERING:
			push_table(ctx, init_setting_spr_1d,
					sizeof(init_setting_spr_1d) / sizeof(struct LCM_setting_table));
			break;
		case SPR_2D_RENDERING:
			push_table(ctx, init_setting_spr_2d,
					sizeof(init_setting_spr_2d) / sizeof(struct LCM_setting_table));
			break;
		default:
			break;
	}
	ctx->prepared = true;
err:
	pr_info("%s: -\n", __func__);
}

static int lcm_panel_init_ext(struct drm_panel *panel)
{
	/* 6.12 mtk_dsi calls ext_funcs.panel_init() after
	 * drm_panel_prepare() (legacy path), matching the 5.10
	 * mi_disp ext_funcs.init() call site. */
	lcm_panel_init(panel);
	return 0;
}


static int panel_doze_enable(struct drm_panel *panel,
	void *dsi, dcs_write_gce cb, void *handle)
{
	struct lcm *ctx = panel_to_lcm(panel);
	char display_off_tb[] = {0x28, 0x00};
	char backlight_off_tb[] = {0x51, 0x00, 0x00};
	char level2_key_enable_tb[] = {0xF0, 0x5A, 0x5A};
	char normal2aod_tb[] = {0x53, 0x24}; // aod mode
	char update_key_tb[] ={0xF7, 0x0F};
	char level2_key_disable_tb[] = {0xF0, 0xA5, 0xA5};
	atomic_set(&doze_enable, 1);
	pr_info("%s !+\n", __func__);
	(void)ctx;

	if (!lcm_panel_is_p0())
		cb(dsi, handle, backlight_off_tb, ARRAY_SIZE(backlight_off_tb));
	else
		cb(dsi, handle, display_off_tb, ARRAY_SIZE(display_off_tb));
	cb(dsi, handle, level2_key_enable_tb, ARRAY_SIZE(level2_key_enable_tb));
	cb(dsi, handle, normal2aod_tb, ARRAY_SIZE(normal2aod_tb));
	cb(dsi, handle, update_key_tb, ARRAY_SIZE(update_key_tb));
	cb(dsi, handle, level2_key_disable_tb, ARRAY_SIZE(level2_key_disable_tb));
	usleep_range(40 * 1000, 40 * 1000 + 10);

	pr_info("%s !-\n", __func__);
	return 0;
}


static int panel_doze_disable(struct drm_panel *panel,
	void *dsi, dcs_write_gce cb, void *handle)
{
	struct lcm *ctx = panel_to_lcm(panel);
	char level2_key_enable_tb[] = {0xF0, 0x5A, 0x5A};
	char aod2normal_tb[] = {0x53, 0x28}; // aod to normal mode
	char backlightoff[] = {0x51, 0x00, 0x00};
	char update_key_tb[] ={0xF7, 0x0F};
	char level2_key_disable_tb[] = {0xF0, 0xA5, 0xA5};
	char display_on_tb[] = {0x29, 0x00};

	pr_info("%s +\n", __func__);
	cb(dsi, handle, level2_key_enable_tb, ARRAY_SIZE(level2_key_enable_tb));
	cb(dsi, handle, aod2normal_tb, ARRAY_SIZE(aod2normal_tb));
	cb(dsi, handle, backlightoff, ARRAY_SIZE(backlightoff));
	cb(dsi, handle, update_key_tb, ARRAY_SIZE(update_key_tb));
	cb(dsi, handle, level2_key_disable_tb, ARRAY_SIZE(level2_key_disable_tb));
	cb(dsi, handle, display_on_tb, ARRAY_SIZE(display_on_tb));
	atomic_set(&doze_enable, 0);

	ctx->doze_brightness_state = DOZE_TO_NORMAL;
	pr_info("%s -\n", __func__);

	return 0;
}

static struct mtk_panel_funcs ext_funcs = {
	.reset = panel_ext_reset,
	.ext_param_set = mtk_panel_ext_param_set,
	.ext_param_get = mtk_panel_ext_param_get,
	.set_backlight_cmdq = lcm_setbacklight_cmdq,
	.mode_switch = mode_switch,
	.doze_enable = panel_doze_enable,
	.doze_disable = panel_doze_disable,
	.panel_init = lcm_panel_init_ext,
};
#endif

struct panel_desc {
	const struct drm_display_mode *modes;
	unsigned int num_modes;

	unsigned int bpc;

	struct {
		unsigned int width;
		unsigned int height;
	} size;

	struct {
		unsigned int prepare;
		unsigned int enable;
		unsigned int disable;
		unsigned int unprepare;
	} delay;
};

static int lcm_get_modes(struct drm_panel *panel, struct drm_connector *connector)
{
	struct drm_display_mode *mode0, *mode1, *mode2, *mode3;

	mode0 = drm_mode_duplicate(connector->dev, &default_mode);
	if (!mode0) {
		dev_err(connector->dev->dev, "failed to add mode %ux%ux@%u\n",
			default_mode.hdisplay, default_mode.vdisplay,
			drm_mode_vrefresh(&default_mode));
		return -ENOMEM;
	}
	drm_mode_set_name(mode0);
	mode0->type = DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED;
	drm_mode_probed_add(connector, mode0);

	mode1 = drm_mode_duplicate(connector->dev, &performence_mode);
	if (!mode1) {
		dev_err(connector->dev->dev, "failed to add mode %ux%ux@%u\n",
			performence_mode.hdisplay, performence_mode.vdisplay,
			drm_mode_vrefresh(&performence_mode));
		return -ENOMEM;
	}
	drm_mode_set_name(mode1);
	mode1->type = DRM_MODE_TYPE_DRIVER;
	drm_mode_probed_add(connector, mode1);

	mode2 = drm_mode_duplicate(connector->dev, &default_mode_fhdp);
	if (!mode2) {
		dev_err(connector->dev->dev, "failed to add mode %ux%ux@%u\n",
			default_mode_fhdp.hdisplay, default_mode_fhdp.vdisplay,
			drm_mode_vrefresh(&default_mode_fhdp));
		return -ENOMEM;
	}
	drm_mode_set_name(mode2);
	mode2->type = DRM_MODE_TYPE_DRIVER;
	drm_mode_probed_add(connector, mode2);

	mode3 = drm_mode_duplicate(connector->dev, &performence_mode_fhdp);
	if (!mode3) {
		dev_err(connector->dev->dev, "failed to add mode %ux%ux@%u\n",
			performence_mode_fhdp.hdisplay, performence_mode_fhdp.vdisplay,
			drm_mode_vrefresh(&performence_mode_fhdp));
		return -ENOMEM;
	}
	drm_mode_set_name(mode3);
	mode3->type = DRM_MODE_TYPE_DRIVER;
	drm_mode_probed_add(connector, mode3);

	connector->display_info.width_mm = 71;
	connector->display_info.height_mm = 153;

	return 1;
}

static const struct drm_panel_funcs lcm_drm_funcs = {
	.disable = lcm_disable,
	.unprepare = lcm_unprepare,
	.prepare = lcm_prepare,
	.enable = lcm_enable,
	.get_modes = lcm_get_modes,
};

static int lcm_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct lcm *ctx;
	struct device_node *backlight;
	int ret;

	ctx = devm_kzalloc(dev, sizeof(struct lcm), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;

	mipi_dsi_set_drvdata(dsi, ctx);
	ctx->dev = dev;
	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;
	dsi->mode_flags = MIPI_DSI_MODE_LPM | MIPI_DSI_MODE_EOT_PACKET
			 | MIPI_DSI_CLOCK_NON_CONTINUOUS;

	backlight = of_parse_phandle(dev->of_node, "backlight", 0);
	if (backlight) {
		ctx->backlight = of_find_backlight_by_node(backlight);
		of_node_put(backlight);

		if (!ctx->backlight)
			return -EPROBE_DEFER;
	}

	ctx->reset_gpio = devm_gpiod_get(dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset_gpio)) {
		dev_err(dev, "%s: cannot get reset-gpios %ld\n",
			__func__, PTR_ERR(ctx->reset_gpio));
		return PTR_ERR(ctx->reset_gpio);
	}
	devm_gpiod_put(dev, ctx->reset_gpio);

	ctx->dvdd_gpio = devm_gpiod_get_index(dev, "dvdd", 0, GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->dvdd_gpio)) {
		dev_err(dev, "%s: cannot get dvdd_gpio 0 %ld\n",
			__func__, PTR_ERR(ctx->dvdd_gpio));
		return PTR_ERR(ctx->dvdd_gpio);
	}
	devm_gpiod_put(dev, ctx->dvdd_gpio);

	ret = lcm_panel_vci_regulator_init(dev);
	if (!ret)
		lcm_panel_vci_enable(dev);
	else
		pr_err("%s init vibr regulator error\n", __func__);

	ret = lcm_panel_vddi_regulator_init(dev);
	if (!ret)
		lcm_panel_vddi_enable(dev);
	else
		pr_err("%s init vrf18_aif regulator error\n", __func__);

	ctx->prepared = true;
	ctx->enabled = true;
	ctx->panel_info = panel_name;
	ctx->dynamic_fps = 60;
	ctx->wqhd_en = true;
	ctx->max_brightness_clone = MAX_BRIGHTNESS_CLONE;
	ctx->spr_status = SPR_2D_RENDERING;
	ctx->dc_status = false;
	ctx->crc_level = 0;

	drm_panel_init(&ctx->panel, dev, &lcm_drm_funcs, DRM_MODE_CONNECTOR_DSI);

	drm_panel_add(&ctx->panel);

	ret = mipi_dsi_attach(dsi);
	if (ret < 0)
		drm_panel_remove(&ctx->panel);

#if defined(CONFIG_MTK_PANEL_EXT)
	//mtk_panel_tch_handle_reg(&ctx->panel);
	ret = mtk_panel_ext_create(dev, &ext_params, &ext_funcs, &ctx->panel);
	if (ret < 0)
		return ret;
#endif

	pr_info("m11r_38_0a_0a_dsc_cmd %s-\n", __func__);

	return ret;
}

static void lcm_remove(struct mipi_dsi_device *dsi)
{
	struct lcm *ctx = mipi_dsi_get_drvdata(dsi);
#if defined(CONFIG_MTK_PANEL_EXT)
	struct mtk_panel_ctx *ext_ctx = find_panel_ctx(&ctx->panel);
#endif

	mipi_dsi_detach(dsi);
	drm_panel_remove(&ctx->panel);

#if defined(CONFIG_MTK_PANEL_EXT)
	mtk_panel_detach(ext_ctx);
	mtk_panel_remove(ext_ctx);
#endif
}

static const struct of_device_id lcm_of_match[] = {
	{ .compatible = "m11r_38_0a_0a_dsc_cmd,lcm", },
	{ }
};

MODULE_DEVICE_TABLE(of, lcm_of_match);

static struct mipi_dsi_driver lcm_driver = {
	.probe = lcm_probe,
	.remove = lcm_remove,
	.driver = {
		.name = "m11r_38_0a_0a_dsc_cmd,lcm",
		.owner = THIS_MODULE,
		.of_match_table = lcm_of_match,
	},
};

module_mipi_dsi_driver(lcm_driver);

module_param_string(oled_wp, oled_wp_cmdline, sizeof(oled_wp_cmdline), 0600);
MODULE_PARM_DESC(oled_wp, "oled_wp=<white_point_info>");

MODULE_AUTHOR("Honghui Tang <tanghonghui@xiaomi.com>");
MODULE_DESCRIPTION("M11r 38 0a 0a dsc wqhd oled panel driver");
MODULE_LICENSE("GPL v2");
