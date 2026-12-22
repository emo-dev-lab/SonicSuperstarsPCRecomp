/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/vk/vk_scale_transfer.h"
#include <assert.h>
#include <limits.h>

static void check(uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh, int enabled,
                  int32_t x, int32_t y, int32_t w, int32_t h,
                  uint32_t ox, uint32_t oy, uint32_t ow, uint32_t oh) {
    vkr_scaled_rect r;
    assert(vkr_scale_scissor(gw, gh, hw, hh, enabled, x, y, w, h, &r));
    assert(r.x == ox && r.y == oy && r.w == ow && r.h == oh);
}

int main(void) {
    vkr_scaled_rect r;
    vkr_scale_extent targets[] = {{1280,720}, {640,360}}, scaled_targets[2];
    assert(vkr_scale_targets(targets, scaled_targets, 2, 1.5f));
    assert(scaled_targets[0].w == 1920 && scaled_targets[0].h == 1080);
    assert(scaled_targets[1].w == 960 && scaled_targets[1].h == 540);
    targets[1] = (vkr_scale_extent){641,360};
    assert(!vkr_scale_targets(targets, scaled_targets, 2, 1.5f));
    targets[1] = (vkr_scale_extent){1,1};
    assert(!vkr_scale_targets(targets, scaled_targets, 2, 2.0f));
    assert(!vkr_scale_targets(targets, scaled_targets, 2, 1.0f));
    assert(!vkr_scale_targets(targets, scaled_targets, 2, 5.0f));
    assert(vkr_storage_overlaps(100, 20, 119, 10));
    assert(vkr_storage_overlaps(119, 10, 100, 20));
    assert(!vkr_storage_overlaps(100, 20, 120, 10));
    assert(!vkr_storage_overlaps(100, 0, 100, 10));
    assert(vkr_storage_overlaps(UINTPTR_MAX - 2, 8, UINTPTR_MAX, 1));
    assert(!vkr_shader_image_supported(-1, -1, 1, 1));
    assert(vkr_shader_image_supported(-1, 0, 0, 0));
    assert(vkr_shader_image_supported(0, VKR_SCALE_NEEDED, 1, 1));
    assert(!vkr_shader_image_supported(0, VKR_SCALE_NEEDED | VKR_SCALE_UNSUPPORTED, 1, 1));
    assert(!vkr_shader_image_supported(72, VKR_SCALE_NEEDED, 1, 1));
    assert(!vkr_shader_image_supported(0, VKR_SCALE_NEEDED, 0, 1));
    assert(!vkr_shader_image_supported(0, VKR_SCALE_NEEDED, 1, 0));
    vkr_shader_scales scales;
    vkr_shader_scales_init(&scales);
    for (int i = 0; i < VKR_SHADER_SCALE_COUNT; i++) assert(scales.value[i] == 1.0f);
    assert(vkr_shader_scales_target(&scales, 1280,720,1920,1080));
    assert(scales.value[0] == 1.5f);
    assert(!vkr_shader_scales_target(&scales, 1280,720,1920,1079));
    assert(scales.value[0] == 1.5f);
    assert(vkr_present_upscales(1920,1080,1280,720,1280,720,1280,720));
    assert(!vkr_present_upscales(1920,1080,1280,720,1280,720,2560,1440));
    assert(vkr_present_upscales(1920,1080,640,360,1280,720,2560,1440));
    assert(!vkr_present_upscales(1920,1080,640,360,1280,720,3840,2160));
    assert(!vkr_present_upscales(1920,1080,1280,720,0,720,1280,720));
    assert(vkr_shader_scales_image(&scales, 3, VKR_SCALE_NEEDED, 1, 640,360,1280,720,1280,720));
    assert(scales.value[4] == -2.0f);
    assert(vkr_shader_scales_image(&scales, 4, VKR_SCALE_NEEDED, 1, 640,360,1280,720,1280,800));
    assert(scales.value[5] == 2.0f);
    assert(vkr_shader_scales_image(&scales, 5, VKR_SCALE_NEEDED, 0, 640,360,960,540,1280,720));
    assert(scales.value[6] == 1.5f);
    assert(vkr_shader_scales_image(&scales, -1, -1, 0, 640,360,640,360,0,0));
    assert(vkr_shader_scales_image(&scales, -1, 0, 0, 640,360,1280,720,0,0));
    assert(!vkr_shader_scales_image(&scales, 0, -1, 0, 640,360,1280,720,0,0));
    assert(!vkr_shader_scales_image(&scales, 0, VKR_SCALE_NEEDED | VKR_SCALE_UNSUPPORTED, 0, 640,360,1280,720,0,0));
    assert(!vkr_shader_scales_image(&scales, 72, VKR_SCALE_NEEDED, 0, 640,360,1280,720,0,0));
    assert(!vkr_shader_scales_image(&scales, 0, VKR_SCALE_NEEDED, 0, 640,360,1280,719,0,0));
    assert(!vkr_shader_scales_image(&scales, 0, VKR_SCALE_NEEDED, 0, 0,360,1280,720,0,0));
    assert(scales.value[1] == 1.0f);
    uint8_t support[1408] = {0}; float value;
    assert(!vkr_shader_scales_write(support, 1347, &scales));
    assert(support[VKR_SHADER_SCALE_OFFSET] == 0);
    assert(vkr_shader_scales_write(support, sizeof support, &scales));
    memcpy(&value, support + VKR_SHADER_SCALE_OFFSET, sizeof value); assert(value == 1.5f);
    memcpy(&value, support + VKR_SHADER_SCALE_OFFSET + 4 * VKR_SHADER_SCALE_STRIDE, sizeof value); assert(value == -2.0f);
    for (int i = 1392; i < 1408; i++) assert(support[i] == 0);

    check(1280,720,1280,720,0,0,0,0,0,0,0,1280,720);
    check(1280,720,1280,720,1,-20,700,120,100,0,700,100,20);
    check(1280,720,2560,1440,1,100,50,300,200,200,100,600,400);
    check(4,4,6,6,1,0,0,1,4,0,0,2,6);
    check(4,4,6,6,1,1,0,1,4,2,0,1,6);
    check(4,4,6,6,1,-2,2,4,5,0,3,3,3);
    check(4,4,6,6,1,2,2,INT32_MAX,INT32_MAX,3,3,3,3);
    assert(!vkr_scale_scissor(4,4,6,6,1,4,0,1,1,&r));
    assert(!vkr_scale_scissor(4,4,6,6,1,1,1,-1,1,&r));
    assert(!vkr_scale_scissor(4,4,2,2,1,1,0,1,1,&r));
    assert(!vkr_scale_scissor(0,4,6,6,0,0,0,0,0,&r));

    assert(vkr_scale_copy_region(4,4,6,6,1,1,2,2,&r));
    assert(r.x == 2 && r.y == 2 && r.w == 3 && r.h == 3);
    assert(vkr_scale_copy_region(4,4,8,8,0,0,4,4,&r));
    assert(r.x == 0 && r.y == 0 && r.w == 8 && r.h == 8);
    assert(!vkr_scale_copy_region(4,4,8,8,-1,0,2,2,&r));
    assert(!vkr_scale_copy_region(4,4,8,8,3,0,2,1,&r));
    assert(!vkr_scale_copy_region(4,4,2,2,1,0,1,1,&r));
    assert(!vkr_scale_copy_region(0,4,8,8,0,0,1,1,&r));
    assert(vkr_scale_sample_pixel(0, 4, 6) == 0);
    assert(vkr_scale_sample_pixel(1, 4, 6) == 2);
    assert(vkr_scale_sample_pixel(2, 4, 6) == 3);
    assert(vkr_scale_sample_pixel(3, 4, 6) == 5);
    assert(vkr_scale_sample_pixel(1, 3, 6) == 3);
    vkr_scaled_transfer transfer;
    assert(vkr_scaled_transfer_plan(&transfer, 4,4,8,8,1,1,2,2,1,2,0,1,4,16,4,4,1));
    assert(transfer.buffer.bufferOffset == 16 && transfer.buffer.bufferRowLength == 4 && transfer.buffer.bufferImageHeight == 4);
    assert(transfer.buffer.imageSubresource.layerCount == 2 && transfer.upload.dstSubresource.baseArrayLayer == 2);
    assert(transfer.upload.dstOffsets[0].x == 2 && transfer.upload.dstOffsets[1].x == 6);
    assert(transfer.download.srcOffsets[0].y == 2 && transfer.download.srcOffsets[1].y == 6);
    assert(vkr_scaled_transfer_plan(&transfer, 4,4,6,6,0,0,4,4,0,1,0,0,1,0,4,4,1));
    assert(vkr_scaled_transfer_plan(&transfer, 4,4,6,6,1,0,2,4,0,1,0,0,1,0,2,4,1));
    assert(transfer.width == 4 && transfer.height == 4 && transfer.scratch_width == 6 && transfer.scratch_height == 6);
    assert(transfer.buffer.imageOffset.x == 1 && transfer.partial.dstOffset.x == 2 && transfer.partial.extent.width == 3);
    assert(vkr_scaled_transfer_plan(&transfer, 4,4,6,6,1,1,2,2,0,1,0,0,1,0,2,2,0));
    assert(transfer.width == 4 && transfer.height == 4 && transfer.buffer.imageOffset.x == 1 && transfer.buffer.imageOffset.y == 1);
    assert(transfer.download.srcOffsets[0].x == 0 && transfer.download.srcOffsets[1].x == 6);
    assert(transfer.download.dstOffsets[1].x == 4 && transfer.download.dstOffsets[1].y == 4);
    assert(!vkr_scaled_transfer_plan(&transfer, 4,4,8,8,0,0,4,4,0,2,0,0,1,0,4,4,0));
    assert(!vkr_scaled_transfer_plan(&transfer, 4,4,8,8,0,0,4,4,0,1,0,0,1,0,3,4,0));
    uint8_t host[36], guest[16];
    for (int y = 0; y < 6; y++) for (int x = 0; x < 6; x++) host[y * 6 + x] = (uint8_t)(10 * y + x);
    assert(vkr_scale_readback(guest, sizeof guest, host, sizeof host, 1, 4,4,6,6,0,0,4,4));
    const uint8_t expected[] = {0,2,3,5,20,22,23,25,30,32,33,35,50,52,53,55};
    assert(memcmp(guest, expected, sizeof expected) == 0);
    const uint8_t sub[] = {22,23,24,32,33,34,42,43,44};
    const uint8_t expected_sub[] = {22,23,32,33};
    assert(vkr_scale_readback(guest, 4, sub, sizeof sub, 1, 4,4,6,6,1,1,2,2));
    assert(memcmp(guest, expected_sub, sizeof expected_sub) == 0);
    assert(!vkr_scale_readback(guest, 3, sub, sizeof sub, 1, 4,4,6,6,1,1,2,2));
    assert(!vkr_scale_readback(guest, 4, sub, sizeof sub - 1, 1, 4,4,6,6,1,1,2,2));
    for (uint32_t gw = 1; gw <= 16; gw++) for (uint32_t hw = gw; hw <= 3 * gw; hw++)
        for (uint32_t x = 0; x < gw; x++) for (uint32_t w = 1; x + w <= gw; w++) {
            assert(vkr_scale_copy_region(gw,1,hw,1,(int32_t)x,0,(int32_t)w,1,&r));
            for (uint32_t p = x; p < x + w; p++) {
                uint32_t sample = vkr_scale_sample_pixel(p, gw, hw);
                assert(sample >= r.x && sample < r.x + r.w);
            }
        }
    return 0;
}
