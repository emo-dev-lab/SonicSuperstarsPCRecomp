/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
// Guest-coordinate to host-image mapping for Vulkan render areas.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef struct { uint32_t x, y, w, h; } vkr_scaled_rect;
typedef struct { uint32_t w, h; } vkr_scale_extent;

static inline int vkr_storage_overlaps(uintptr_t a, uint64_t an, uintptr_t b, uint64_t bn) {
    if (!an || !bn) return 0;
    return a <= b ? (uint64_t)(b - a) < an : (uint64_t)(a - b) < bn;
}

// All attachments in one pass must have the same representable scale.
static inline int vkr_scale_targets(const vkr_scale_extent *guest, vkr_scale_extent *host, size_t count, float scale) {
    if (!guest || !host || !count || !(scale > 1.0f && scale <= 4.0f)) return 0;
    for (size_t i = 0; i < count; i++) {
        if (guest[i].w <= 1 || guest[i].h <= 1) return 0;
        double w = (double)guest[i].w * scale + 0.5, h = (double)guest[i].h * scale + 0.5;
        if (w > INT32_MAX || h > INT32_MAX) return 0;
        host[i] = (vkr_scale_extent){(uint32_t)w, (uint32_t)h};
        if ((uint64_t)host[i].w * guest[i].h != (uint64_t)host[i].h * guest[i].w ||
            (i && (uint64_t)host[i].w * guest[0].w != (uint64_t)host[0].w * guest[i].w)) return 0;
    }
    return 1;
}

enum { VKR_SHADER_SCALE_COUNT = 73, VKR_SHADER_SCALE_OFFSET = 192, VKR_SHADER_SCALE_STRIDE = 16,
       VKR_SCALE_UNSUPPORTED = 1, VKR_SCALE_NEEDED = 2 };
typedef struct { float value[VKR_SHADER_SCALE_COUNT]; } vkr_shader_scales;

static inline int vkr_shader_image_supported(int slot, int flags, int stage_supported, int has_support) {
    if (flags < 0) return 0;
    if (!(flags & VKR_SCALE_NEEDED)) return 1;
    return !(flags & VKR_SCALE_UNSUPPORTED) && slot >= 0 && slot < VKR_SHADER_SCALE_COUNT - 1 &&
           stage_supported && has_support;
}

static inline void vkr_shader_scales_init(vkr_shader_scales *s) {
    for (int i = 0; i < VKR_SHADER_SCALE_COUNT; i++) s->value[i] = 1.0f;
}

static inline int vkr_shader_scales_write(void *buf, size_t size, const vkr_shader_scales *s) {
    if (size < VKR_SHADER_SCALE_OFFSET + VKR_SHADER_SCALE_STRIDE * (VKR_SHADER_SCALE_COUNT - 1) + sizeof(float)) return 0;
    for (int i = 0; i < VKR_SHADER_SCALE_COUNT; i++)
        memcpy((uint8_t *)buf + VKR_SHADER_SCALE_OFFSET + VKR_SHADER_SCALE_STRIDE * i, &s->value[i], sizeof(float));
    return 1;
}

static inline int vkr_shader_scale_ratio(uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh, float *out) {
    if (!gw || !gh || !hw || !hh || (uint64_t)hw * gh != (uint64_t)hh * gw) return 0;
    *out = (float)hw / (float)gw;
    return 1;
}

static inline int vkr_shader_scales_target(vkr_shader_scales *s, uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh) {
    return vkr_shader_scale_ratio(gw, gh, hw, hh, &s->value[0]);
}

static inline int vkr_present_upscales(float window_w, float window_h, float crop_w, float crop_h,
                                       uint32_t guest_w, uint32_t guest_h, uint32_t host_w, uint32_t host_h) {
    if (!guest_w || !guest_h || !host_w || !host_h || crop_w <= 0 || crop_h <= 0) return 0;
    float pixel_w = crop_w * ((float)host_w / guest_w), pixel_h = crop_h * ((float)host_h / guest_h);
    return window_w > pixel_w * 1.01f && window_h > pixel_h * 1.01f;
}

static inline int vkr_shader_scales_image(vkr_shader_scales *s, int slot, int flags, int fragment,
                                          uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh,
                                          uint32_t target_w, uint32_t target_h) {
    if (!gw || !gh || !hw || !hh) return 0;
    if (gw == hw && gh == hh) return 1;
    if (flags < 0) return 0;
    if (!(flags & VKR_SCALE_NEEDED)) return 1;
    if ((flags & VKR_SCALE_UNSUPPORTED) || slot < 0 || slot >= VKR_SHADER_SCALE_COUNT - 1) return 0;
    float scale;
    if (!vkr_shader_scale_ratio(gw, gh, hw, hh, &scale)) return 0;
    if (fragment && target_w && target_h && (uint64_t)target_w * gh == (uint64_t)target_h * gw) scale = -scale;
    s->value[slot + 1] = scale;
    return 1;
}

static inline uint32_t vkr_scale_edge(uint32_t edge, uint32_t guest, uint32_t host) {
    return (uint32_t)(((uint64_t)edge * host + guest / 2) / guest);
}

static inline int vkr_scale_scissor(uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh,
                                    int enabled, int32_t x, int32_t y, int32_t w, int32_t h,
                                    vkr_scaled_rect *out) {
    if (!gw || !gh || !hw || !hh) return 0;
    int64_t x0 = 0, y0 = 0, x1 = gw, y1 = gh;
    if (enabled) {
        x0 = x > 0 ? x : 0; y0 = y > 0 ? y : 0;
        x1 = (int64_t)x + w; y1 = (int64_t)y + h;
        if (x1 > gw) x1 = gw; if (y1 > gh) y1 = gh;
    }
    if (x1 <= x0 || y1 <= y0) return 0;
    uint32_t a = vkr_scale_edge((uint32_t)x0, gw, hw), b = vkr_scale_edge((uint32_t)x1, gw, hw);
    uint32_t c = vkr_scale_edge((uint32_t)y0, gh, hh), d = vkr_scale_edge((uint32_t)y1, gh, hh);
    if (b <= a || d <= c) return 0;
    *out = (vkr_scaled_rect){a, c, b - a, d - c};
    return 1;
}

// Unlike scissors, copy regions must fit entirely inside the guest image.
static inline int vkr_scale_copy_region(uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh,
                                        int32_t x, int32_t y, int32_t w, int32_t h,
                                        vkr_scaled_rect *out) {
    if (x < 0 || y < 0 || w <= 0 || h <= 0 ||
        (int64_t)x + w > gw || (int64_t)y + h > gh) return 0;
    if (!vkr_scale_scissor(gw, gh, hw, hh, 1, x, y, w, h, out)) return 0;
    return (uint64_t)out->x + out->w <= INT32_MAX &&
           (uint64_t)out->y + out->h <= INT32_MAX;
}

static inline uint32_t vkr_scale_sample_pixel(uint32_t pixel, uint32_t guest, uint32_t host) {
    return (uint32_t)(((uint64_t)pixel * host + host / 2) / guest);
}

static inline int vkr_scale_readback(void *dst, size_t dst_size, const void *src, size_t src_size, size_t bpp,
                                     uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh,
                                     int32_t x, int32_t y, int32_t w, int32_t h) {
    vkr_scaled_rect mapped;
    if (!dst || !src || !bpp || hw < gw || hh < gh ||
        !vkr_scale_copy_region(gw, gh, hw, hh, x, y, w, h, &mapped)) return 0;
    if ((size_t)mapped.w > SIZE_MAX / bpp || (size_t)mapped.h > src_size / ((size_t)mapped.w * bpp) ||
        (size_t)w > SIZE_MAX / bpp || (size_t)h > dst_size / ((size_t)w * bpp)) return 0;
    size_t src_row = (size_t)mapped.w * bpp, dst_row = (size_t)w * bpp;
    for (int32_t j = 0; j < h; j++) {
        uint32_t sy = vkr_scale_sample_pixel((uint32_t)y + (uint32_t)j, gh, hh) - mapped.y;
        for (int32_t i = 0; i < w; i++) {
            uint32_t sx = vkr_scale_sample_pixel((uint32_t)x + (uint32_t)i, gw, hw) - mapped.x;
            if (sx >= mapped.w || sy >= mapped.h) return 0;
            memcpy((uint8_t *)dst + (size_t)j * dst_row + (size_t)i * bpp,
                   (const uint8_t *)src + (size_t)sy * src_row + (size_t)sx * bpp, bpp);
        }
    }
    return 1;
}
