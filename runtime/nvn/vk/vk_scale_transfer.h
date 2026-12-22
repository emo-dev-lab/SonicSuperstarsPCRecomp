/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#pragma once
#include "vk_render_scale.h"
#include <vulkan/vulkan.h>

typedef struct {
    VkBufferImageCopy buffer;
    VkImageBlit upload, download;
    VkImageCopy partial;
    uint32_t width, height, layers, scratch_width, scratch_height;
} vkr_scaled_transfer;

static inline void vkr_rescale_image_record(VkCommandBuffer cb, VkImage src, VkImageLayout src_layout, uint32_t src_w, uint32_t src_h,
                                             VkImage dst, VkImageLayout dst_layout, uint32_t dst_w, uint32_t dst_h, VkImageAspectFlags aspects) {
    const VkImageAspectFlags bits[] = {VK_IMAGE_ASPECT_COLOR_BIT, VK_IMAGE_ASPECT_DEPTH_BIT, VK_IMAGE_ASPECT_STENCIL_BIT};
    for (unsigned i = 0; i < sizeof bits / sizeof bits[0]; i++) if (aspects & bits[i]) {
        VkImageSubresourceLayers sub = {bits[i], 0, 0, 1};
        VkImageBlit blit = {sub, {{0, 0, 0}, {(int32_t)src_w, (int32_t)src_h, 1}},
                            sub, {{0, 0, 0}, {(int32_t)dst_w, (int32_t)dst_h, 1}}};
        vkCmdBlitImage(cb, src, src_layout, dst, dst_layout, 1, &blit, VK_FILTER_NEAREST);
    }
}

static inline int vkr_scaled_transfer_plan(vkr_scaled_transfer *p, uint32_t gw, uint32_t gh, uint32_t hw, uint32_t hh,
                                           int32_t x, int32_t y, int32_t w, int32_t h,
                                           int32_t z, uint32_t layers, uint32_t level, uint32_t base_layer, uint32_t image_layers,
                                           VkDeviceSize offset, uint32_t row_texels, uint32_t image_rows, int upload) {
    vkr_scaled_rect host;
    if (!p || hw < gw || hh < gh || z < 0 || !layers || row_texels < (uint32_t)w || image_rows < (uint32_t)h ||
        !vkr_scale_copy_region(gw, gh, hw, hh, x, y, w, h, &host) ||
        (uint64_t)base_layer + (uint32_t)z + layers > image_layers) return 0;
    int fractional_partial = (x || y || (uint32_t)w != gw || (uint32_t)h != gh) && (hw % gw || hh % gh);
    VkImageSubresourceLayers native_sub = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, layers};
    VkImageSubresourceLayers host_sub = {VK_IMAGE_ASPECT_COLOR_BIT, level, base_layer + (uint32_t)z, layers};
    VkOffset3D native_end = {w, h, 1};
    VkOffset3D host_start = {(int32_t)host.x, (int32_t)host.y, 0};
    VkOffset3D host_end = {(int32_t)(host.x + host.w), (int32_t)(host.y + host.h), 1};
    VkOffset3D buffer_start = {0, 0, 0};
    if (fractional_partial) {
        if (gw > INT32_MAX || gh > INT32_MAX || hw > INT32_MAX || hh > INT32_MAX) return 0;
        buffer_start = (VkOffset3D){x, y, 0};
        native_end = (VkOffset3D){(int32_t)gw, (int32_t)gh, 1};
        host_start = (VkOffset3D){0, 0, 0};
        host_end = (VkOffset3D){(int32_t)hw, (int32_t)hh, 1};
    }
    *p = (vkr_scaled_transfer){
        {offset, row_texels, image_rows, native_sub, buffer_start, {(uint32_t)w, (uint32_t)h, 1}},
        {native_sub, {{0, 0, 0}, native_end}, host_sub, {host_start, host_end}},
        {host_sub, {host_start, host_end}, native_sub, {{0, 0, 0}, native_end}},
        {native_sub, {(int32_t)host.x, (int32_t)host.y, 0}, host_sub, {(int32_t)host.x, (int32_t)host.y, 0}, {host.w, host.h, 1}},
        fractional_partial ? gw : (uint32_t)w, fractional_partial ? gh : (uint32_t)h, layers,
        fractional_partial && upload ? hw : 0, fractional_partial && upload ? hh : 0
    };
    return 1;
}

static inline void vkr_scaled_transfer_record(VkCommandBuffer cb, VkImage temp, VkImage scratch, VkBuffer buffer, VkImage image,
                                               VkImageLayout layout, const vkr_scaled_transfer *p, int upload) {
    VkImageMemoryBarrier2 b = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, NULL,
        VK_PIPELINE_STAGE_2_NONE, 0, VK_PIPELINE_STAGE_2_ALL_TRANSFER_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
        VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED,
        temp, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, p->layers}};
    VkDependencyInfo d = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 0, NULL, 0, NULL, 1, &b};
    vkCmdPipelineBarrier2(cb, &d);
    if (upload && p->scratch_width) {
        vkCmdBlitImage(cb, image, layout, temp, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &p->download, VK_FILTER_NEAREST);
        b.srcStageMask = VK_PIPELINE_STAGE_2_BLIT_BIT; b.srcAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
        b.dstStageMask = VK_PIPELINE_STAGE_2_COPY_BIT; b.dstAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
        b.oldLayout = b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
        vkCmdPipelineBarrier2(cb, &d);
    }
    if (upload) vkCmdCopyBufferToImage(cb, buffer, temp, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &p->buffer);
    else vkCmdBlitImage(cb, image, layout, temp, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &p->download, VK_FILTER_NEAREST);
    b.srcStageMask = VK_PIPELINE_STAGE_2_ALL_TRANSFER_BIT; b.srcAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
    b.dstStageMask = VK_PIPELINE_STAGE_2_ALL_TRANSFER_BIT; b.dstAccessMask = VK_ACCESS_2_TRANSFER_READ_BIT;
    b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL; b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
    vkCmdPipelineBarrier2(cb, &d);
    if (upload && p->scratch_width) {
        b.image = scratch; b.srcStageMask = VK_PIPELINE_STAGE_2_NONE; b.srcAccessMask = 0;
        b.dstStageMask = VK_PIPELINE_STAGE_2_BLIT_BIT; b.dstAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
        b.oldLayout = VK_IMAGE_LAYOUT_UNDEFINED; b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
        vkCmdPipelineBarrier2(cb, &d);
        VkImageBlit blit = p->upload; blit.dstSubresource = p->partial.srcSubresource;
        vkCmdBlitImage(cb, temp, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, scratch, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &blit, VK_FILTER_NEAREST);
        b.srcStageMask = VK_PIPELINE_STAGE_2_BLIT_BIT; b.srcAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
        b.dstStageMask = VK_PIPELINE_STAGE_2_COPY_BIT; b.dstAccessMask = VK_ACCESS_2_TRANSFER_READ_BIT;
        b.oldLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL; b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
        vkCmdPipelineBarrier2(cb, &d);
        b.image = image; b.srcStageMask = VK_PIPELINE_STAGE_2_BLIT_BIT; b.srcAccessMask = VK_ACCESS_2_TRANSFER_READ_BIT;
        b.dstStageMask = VK_PIPELINE_STAGE_2_COPY_BIT; b.dstAccessMask = VK_ACCESS_2_TRANSFER_WRITE_BIT;
        b.oldLayout = b.newLayout = layout;
        b.subresourceRange = (VkImageSubresourceRange){VK_IMAGE_ASPECT_COLOR_BIT, p->partial.dstSubresource.mipLevel, 1,
                                                       p->partial.dstSubresource.baseArrayLayer, p->layers};
        vkCmdPipelineBarrier2(cb, &d);
        vkCmdCopyImage(cb, scratch, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, image, layout, 1, &p->partial);
    } else if (upload) vkCmdBlitImage(cb, temp, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, image, layout, 1, &p->upload, VK_FILTER_NEAREST);
    else vkCmdCopyImageToBuffer(cb, temp, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buffer, 1, &p->buffer);
}
