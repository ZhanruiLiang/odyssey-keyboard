/*
 * Shows the Odyssey logo on the OLED for a moment at boot (CONFIG_ODYSSEY_BOOT_LOGO).
 *
 * The logo is drawn on LVGL's top layer, so it covers whichever status screen is in use. LVGL's
 * timers run on ZMK's display work queue, the only place where LVGL may be used after boot.
 */

#include <zephyr/init.h>
#include <lvgl.h>

#include "boot_logo.h"

/* These look swapped because the panel inverts its picture: what LVGL calls white stays dark. */
#define DARK lv_color_white()
#define LIT lv_color_black()

static void fill_box(lv_layer_t *layer, int x, int y, int width, int height, lv_color_t color) {
    lv_draw_rect_dsc_t rect;
    lv_area_t box = {x, y, x + width - 1, y + height - 1};

    lv_draw_rect_dsc_init(&rect);
    rect.bg_color = color;
    lv_draw_rect(layer, &rect, &box);
}

static void draw_logo(lv_event_t *event) {
    lv_layer_t *layer = lv_event_get_layer(event);
    int left = (LV_HOR_RES - LOGO_WIDTH) / 2;
    int top = (LV_VER_RES - LOGO_HEIGHT) / 2;

    fill_box(layer, 0, 0, LV_HOR_RES, LV_VER_RES, DARK);

    /* one box for each run of lit pixels in a row */
    for (int y = 0; y < LOGO_HEIGHT; y++) {
        int x = 0;

        while (x < LOGO_WIDTH) {
            int start = x;

            while (x < LOGO_WIDTH && logo[y][x] == '#') {
                x++;
            }
            if (x > start) {
                fill_box(layer, left + start, top + y, x - start, 1, LIT);
            } else {
                x++;
            }
        }
    }
}

static void hide_logo(lv_timer_t *timer) {
    lv_obj_remove_event_cb(lv_layer_top(), draw_logo);
    lv_obj_invalidate(lv_layer_top());
    lv_timer_delete(timer);
}

static void show_logo(lv_timer_t *timer) {
    lv_obj_add_event_cb(lv_layer_top(), draw_logo, LV_EVENT_DRAW_MAIN, NULL);
    lv_obj_invalidate(lv_layer_top());

    lv_timer_set_cb(timer, hide_logo);
    lv_timer_set_period(timer, CONFIG_ODYSSEY_BOOT_LOGO_MS);
}

static int boot_logo_init(void) {
    /* LVGL does not start if no display answers */
    if (lv_is_initialized()) {
        /* runs as soon as the display is on, just before the first picture is drawn */
        lv_timer_create(show_logo, 0, NULL);
    }
    return 0;
}

/* after LVGL's own start (CONFIG_LV_Z_INIT_PRIORITY, 90) and before ZMK starts using it in main() */
SYS_INIT(boot_logo_init, APPLICATION, 99);
