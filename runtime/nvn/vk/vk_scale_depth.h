/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#pragma once
#include <vulkan/vulkan.h>

/* Buffer copies preserve the raw depth/stencil representation; integer images
   provide nearest-neighbour scaling on devices without depth/stencil blits. */
typedef struct {
    VkImage src, dst;
    VkImageAspectFlags aspect;
} vkr_depth_scale_plane;

static inline VkFormat vkr_depth_scale_format(VkFormat format) {
    switch (format) {
    case VK_FORMAT_D16_UNORM:
    case VK_FORMAT_D16_UNORM_S8_UINT: return VK_FORMAT_R16_UINT;
    case VK_FORMAT_X8_D24_UNORM_PACK32:
    case VK_FORMAT_D24_UNORM_S8_UINT:
    case VK_FORMAT_D32_SFLOAT:
    case VK_FORMAT_D32_SFLOAT_S8_UINT: return VK_FORMAT_R32_UINT;
    default: return VK_FORMAT_UNDEFINED;
    }
}

static inline void vkr_depth_scale_barrier(VkCommandBuffer cb, VkPipelineStageFlags2 src_stage, VkAccessFlags2 src_access,
                                           VkPipelineStageFlags2 dst_stage, VkAccessFlags2 dst_access) {
    VkMemoryBarrier2 b = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, src_stage, src_access, dst_stage, dst_access};
    VkDependencyInfo d = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &b, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &d);
}

static inline void vkr_depth_scale_image_barrier(VkCommandBuffer cb, VkImage image, VkImageLayout old_layout,
                                                 VkImageLayout new_layout, VkPipelineStageFlags2 src_stage,
                                                 VkAccessFlags2 src_access, VkPipelineStageFlags2 dst_stage,
                                                 VkAccessFlags2 dst_access) {
    VkImageMemoryBarrier2 b = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, NULL, src_stage, src_access, dst_stage, dst_access,
        old_layout, new_layout, VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED, image,
        {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    VkDependencyInfo d = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 0, NULL, 0, NULL, 1, &b};
    vkCmdPipelineBarrier2(cb, &d);
}

static inline void vkr_depth_scale_record(VkCommandBuffer cb, VkImage src, VkImage dst, uint32_t src_w, uint32_t src_h,
                                          uint32_t dst_w, uint32_t dst_h, VkBuffer buffer,
                                          const vkr_depth_scale_plane *planes, unsigned count) {
    for (unsigned i = 0; i < count; i++) {
        const vkr_depth_scale_plane *p = &planes[i];
        VkImageSubresourceLayers ds = {p->aspect, 0, 0, 1}, color = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
        VkBufferImageCopy source = {0, 0, 0, ds, {0, 0, 0}, {src_w, src_h, 1}};
        VkBufferImageCopy target = {0, 0, 0, ds, {0, 0, 0}, {dst_w, dst_h, 1}};
        VkBufferImageCopy color_source = source, color_target = target;
        color_source.imageSubresource = color; color_target.imageSubresource = color;
        VkImageBlit blit = {color, {{0, 0, 0}, {(int32_t)src_w, (int32_t)src_h, 1}},
                            color, {{0, 0, 0}, {(int32_t)dst_w, (int32_t)dst_h, 1}}};
        vkr_depth_scale_image_barrier(cb, p->src, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                                      VK_PIPELINE_STAGE_2_NONE, 0, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT);
        vkr_depth_scale_image_barrier(cb, p->dst, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                                      VK_PIPELINE_STAGE_2_NONE, 0, VK_PIPELINE_STAGE_2_BLIT_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT);
        vkCmdCopyImageToBuffer(cb, src, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buffer, 1, &source);
        vkr_depth_scale_barrier(cb, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                                VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT);
        vkCmdCopyBufferToImage(cb, buffer, p->src, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &color_source);
        vkr_depth_scale_image_barrier(cb, p->src, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                                      VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                                      VK_PIPELINE_STAGE_2_BLIT_BIT, VK_ACCESS_2_TRANSFER_READ_BIT);
        vkCmdBlitImage(cb, p->src, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, p->dst, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &blit, VK_FILTER_NEAREST);
        vkr_depth_scale_image_barrier(cb, p->dst, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                                      VK_PIPELINE_STAGE_2_BLIT_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                                      VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT);
        vkr_depth_scale_barrier(cb, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT,
                                VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT);
        vkCmdCopyImageToBuffer(cb, p->dst, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buffer, 1, &color_target);
        vkr_depth_scale_barrier(cb, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                                VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT);
        vkCmdCopyBufferToImage(cb, buffer, dst, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &target);
        vkr_depth_scale_barrier(cb, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT | VK_ACCESS_2_TRANSFER_WRITE_BIT,
                                VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_READ_BIT | VK_ACCESS_2_TRANSFER_WRITE_BIT);
    }
}
