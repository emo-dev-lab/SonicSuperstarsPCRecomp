/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/vk/vk_scale_transfer.h"
#include "../runtime/nvn/vk/vk_scale_depth.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "failed: %s (%s:%d)\n", #x, __FILE__, __LINE__); exit(1); } } while (0)
static int errors;
static VKAPI_ATTR VkBool32 VKAPI_CALL debug_message(VkDebugUtilsMessageSeverityFlagBitsEXT severity, VkDebugUtilsMessageTypeFlagsEXT type,
                                                     const VkDebugUtilsMessengerCallbackDataEXT *data, void *user) {
    (void)user;
    if (severity & VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT) {
        if (type & VK_DEBUG_UTILS_MESSAGE_TYPE_VALIDATION_BIT_EXT) { errors++; fprintf(stderr, "validation: %s\n", data->pMessage); }
        else fprintf(stderr, "Vulkan loader: %s\n", data->pMessage);
    }
    return VK_FALSE;
}

static VkDevice dev;
static VkPhysicalDeviceMemoryProperties memories;
typedef struct { VkImage image; VkDeviceMemory memory; } image_t;
typedef struct { VkBuffer buffer; VkDeviceMemory memory; uint8_t *map; } buffer_t;

static uint32_t mem_type(uint32_t bits, VkMemoryPropertyFlags flags) {
    for (uint32_t i = 0; i < memories.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (memories.memoryTypes[i].propertyFlags & flags) == flags) return i;
    CHECK(0); return 0;
}
static image_t make_image_format(uint32_t w, uint32_t h, uint32_t layers, VkFormat format) {
    image_t out = {0};
    VkImageCreateInfo ci = {VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, NULL, 0, VK_IMAGE_TYPE_2D, format,
                            {w, h, 1}, 1, layers, VK_SAMPLE_COUNT_1_BIT, VK_IMAGE_TILING_OPTIMAL,
                            VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT, VK_SHARING_MODE_EXCLUSIVE, 0, NULL, VK_IMAGE_LAYOUT_UNDEFINED};
    CHECK(vkCreateImage(dev, &ci, NULL, &out.image) == VK_SUCCESS);
    VkMemoryRequirements mr; vkGetImageMemoryRequirements(dev, out.image, &mr);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, mr.size, mem_type(mr.memoryTypeBits, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)};
    CHECK(vkAllocateMemory(dev, &ai, NULL, &out.memory) == VK_SUCCESS);
    CHECK(vkBindImageMemory(dev, out.image, out.memory, 0) == VK_SUCCESS);
    return out;
}
static image_t make_image(uint32_t w, uint32_t h, uint32_t layers) { return make_image_format(w, h, layers, VK_FORMAT_R8G8B8A8_UNORM); }
static buffer_t make_buffer(VkDeviceSize size) {
    buffer_t out = {0};
    VkBufferCreateInfo ci = {VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, NULL, 0, size, VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT,
                             VK_SHARING_MODE_EXCLUSIVE, 0, NULL};
    CHECK(vkCreateBuffer(dev, &ci, NULL, &out.buffer) == VK_SUCCESS);
    VkMemoryRequirements mr; vkGetBufferMemoryRequirements(dev, out.buffer, &mr);
    VkMemoryAllocateInfo ai = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, mr.size,
                               mem_type(mr.memoryTypeBits, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)};
    CHECK(vkAllocateMemory(dev, &ai, NULL, &out.memory) == VK_SUCCESS);
    CHECK(vkBindBufferMemory(dev, out.buffer, out.memory, 0) == VK_SUCCESS);
    CHECK(vkMapMemory(dev, out.memory, 0, size, 0, (void **)&out.map) == VK_SUCCESS);
    return out;
}
static void free_image(image_t *i) { vkDestroyImage(dev, i->image, NULL); vkFreeMemory(dev, i->memory, NULL); }
static void free_buffer(buffer_t *b) { vkUnmapMemory(dev, b->memory); vkDestroyBuffer(dev, b->buffer, NULL); vkFreeMemory(dev, b->memory, NULL); }
static void image_barrier_aspects(VkCommandBuffer cb, VkImage image, VkImageLayout old, VkImageLayout next, uint32_t layers, VkImageAspectFlags aspects) {
    VkImageMemoryBarrier2 b = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER_2, NULL,
                              old == VK_IMAGE_LAYOUT_UNDEFINED ? VK_PIPELINE_STAGE_2_NONE : VK_PIPELINE_STAGE_2_ALL_TRANSFER_BIT,
                              old == VK_IMAGE_LAYOUT_UNDEFINED ? 0 : VK_ACCESS_2_TRANSFER_WRITE_BIT,
                              VK_PIPELINE_STAGE_2_ALL_TRANSFER_BIT, VK_ACCESS_2_TRANSFER_READ_BIT | VK_ACCESS_2_TRANSFER_WRITE_BIT,
                              old, next, VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED, image, {aspects, 0, 1, 0, layers}};
    VkDependencyInfo d = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 0, NULL, 0, NULL, 1, &b};
    vkCmdPipelineBarrier2(cb, &d);
}
static void image_barrier(VkCommandBuffer cb, VkImage image, VkImageLayout old, VkImageLayout next, uint32_t layers) {
    image_barrier_aspects(cb, image, old, next, layers, VK_IMAGE_ASPECT_COLOR_BIT);
}
static void run_case(VkQueue queue, VkCommandPool pool, uint32_t host, int partial) {
    const uint32_t guest = 4, layers = partial ? 2 : 1, width = partial ? 2 : 4, height = partial ? 2 : 4;
    const uint32_t row = 4, rows = 4, size = row * rows * layers * 4;
    buffer_t input = make_buffer(size), output = make_buffer(size);
    for (uint32_t i = 0; i < size; i++) input.map[i] = (uint8_t)(i * 13 + 7);
    memset(output.map, 0xa5, size);
    image_t scaled = make_image(host, host, layers), upload = make_image(width, height, layers), download = make_image(width, height, layers);
    vkr_scaled_transfer plan;
    CHECK(vkr_scaled_transfer_plan(&plan, guest, guest, host, host, partial ? 1 : 0, partial ? 1 : 0,
                                   width, height, 0, layers, 0, 0, layers, 0, row, rows, 1));
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_GENERAL, layers);
    vkr_scaled_transfer_record(cb, upload.image, VK_NULL_HANDLE, input.buffer, scaled.image, VK_IMAGE_LAYOUT_GENERAL, &plan, 1);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL, layers);
    vkr_scaled_transfer_record(cb, download.image, VK_NULL_HANDLE, output.buffer, scaled.image, VK_IMAGE_LAYOUT_GENERAL, &plan, 0);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    for (uint32_t z = 0; z < layers; z++) for (uint32_t y = 0; y < rows; y++) for (uint32_t x = 0; x < row; x++)
        for (uint32_t c = 0; c < 4; c++) {
            uint32_t i = ((z * rows + y) * row + x) * 4 + c;
            CHECK(output.map[i] == (x < width && y < height ? input.map[i] : 0xa5));
        }
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    free_image(&upload); free_image(&download); free_image(&scaled); free_buffer(&input); free_buffer(&output);
}

static void run_fractional_partial_download(VkQueue queue, VkCommandPool pool) {
    const uint32_t host = 6, guest = 4, layers = 3, copied_layers = 2, row = 4, rows = 3;
    const uint32_t input_size = host * host * layers * 4, output_size = row * rows * copied_layers * 4;
    buffer_t input = make_buffer(input_size), output = make_buffer(output_size);
    for (uint32_t i = 0; i < input_size; i++) input.map[i] = (uint8_t)(i * 13 + 7);
    memset(output.map, 0xa5, output_size);
    vkr_scaled_transfer plan;
    CHECK(vkr_scaled_transfer_plan(&plan, guest, guest, host, host, 1, 1, 2, 2,
                                   1, copied_layers, 0, 0, layers, 0, row, rows, 0));
    image_t scaled = make_image(host, host, layers), temp = make_image(plan.width, plan.height, copied_layers);
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, layers);
    VkBufferImageCopy copy = {0, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, layers}, {0, 0, 0}, {host, host, 1}};
    vkCmdCopyBufferToImage(cb, input.buffer, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &copy);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_GENERAL, layers);
    vkr_scaled_transfer_record(cb, temp.image, VK_NULL_HANDLE, output.buffer, scaled.image, VK_IMAGE_LAYOUT_GENERAL, &plan, 0);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    for (uint32_t z = 0; z < copied_layers; z++) for (uint32_t y = 0; y < rows; y++) for (uint32_t x = 0; x < row; x++)
        for (uint32_t c = 0; c < 4; c++) {
            uint32_t i = ((z * rows + y) * row + x) * 4 + c;
            uint32_t sx = ((2 * (1 + x) + 1) * host) / (2 * guest);
            uint32_t sy = ((2 * (1 + y) + 1) * host) / (2 * guest);
            uint32_t src = (((z + 1) * host + sy) * host + sx) * 4 + c;
            CHECK(output.map[i] == (x < 2 && y < 2 ? input.map[src] : 0xa5));
        }
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    free_image(&temp); free_image(&scaled); free_buffer(&input); free_buffer(&output);
}

static void run_fractional_partial_upload(VkQueue queue, VkCommandPool pool) {
    const uint32_t guest = 4, host = 6, layers = 3, n = 2, row = 4, rows = 3;
    const uint32_t full_size = host * host * layers * 4, patch_size = row * rows * n * 4, ref_size = host * host * n * 4;
    buffer_t input = make_buffer(full_size), patch = make_buffer(patch_size), output = make_buffer(full_size), reference = make_buffer(ref_size);
    for (uint32_t i = 0; i < full_size; i++) input.map[i] = (uint8_t)(i * 13 + 7);
    for (uint32_t i = 0; i < patch_size; i++) patch.map[i] = (uint8_t)(i * 19 + 3);
    vkr_scaled_transfer plan;
    CHECK(vkr_scaled_transfer_plan(&plan, guest, guest, host, host, 1, 1, 2, 2, 1, n, 0, 0, layers, 0, row, rows, 1));
    image_t scaled = make_image(host, host, layers), temp = make_image(plan.width, plan.height, n);
    image_t scratch = make_image(plan.scratch_width, plan.scratch_height, n);
    image_t ref_guest = make_image(guest, guest, n), ref_host = make_image(host, host, n);
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, layers);
    VkBufferImageCopy full = {0, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, layers}, {0, 0, 0}, {host, host, 1}};
    vkCmdCopyBufferToImage(cb, input.buffer, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &full);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_GENERAL, layers);
    image_barrier(cb, ref_guest.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, n);
    vkCmdBlitImage(cb, scaled.image, VK_IMAGE_LAYOUT_GENERAL, ref_guest.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &plan.download, VK_FILTER_NEAREST);
    image_barrier(cb, ref_guest.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, n);
    vkCmdCopyBufferToImage(cb, patch.buffer, ref_guest.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &plan.buffer);
    image_barrier(cb, ref_guest.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, n);
    image_barrier(cb, ref_host.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, n);
    VkImageBlit blit = plan.upload; blit.dstSubresource = plan.partial.srcSubresource;
    vkCmdBlitImage(cb, ref_guest.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, ref_host.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &blit, VK_FILTER_NEAREST);
    image_barrier(cb, ref_host.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, n);
    vkr_scaled_transfer_record(cb, temp.image, scratch.image, patch.buffer, scaled.image, VK_IMAGE_LAYOUT_GENERAL, &plan, 1);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, layers);
    vkCmdCopyImageToBuffer(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, output.buffer, 1, &full);
    VkBufferImageCopy ref = {0, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, n}, {0, 0, 0}, {host, host, 1}};
    vkCmdCopyImageToBuffer(cb, ref_host.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, reference.buffer, 1, &ref);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    for (uint32_t z = 0; z < layers; z++) for (uint32_t y = 0; y < host; y++) for (uint32_t x = 0; x < host; x++)
        for (uint32_t c = 0; c < 4; c++) {
            uint32_t i = ((z * host + y) * host + x) * 4 + c;
            int changed = z && x >= 2 && x < 5 && y >= 2 && y < 5;
            uint32_t ri = (((z ? z - 1 : 0) * host + y) * host + x) * 4 + c;
            CHECK(output.map[i] == (changed ? reference.map[ri] : input.map[i]));
        }
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    free_image(&scaled); free_image(&temp); free_image(&scratch); free_image(&ref_guest); free_image(&ref_host);
    free_buffer(&input); free_buffer(&patch); free_buffer(&output); free_buffer(&reference);
}

static void run_resize_case(VkQueue queue, VkCommandPool pool, uint32_t host) {
    const uint32_t size = 4 * 4 * 4;
    buffer_t input = make_buffer(size), output = make_buffer(size);
    for (uint32_t i = 0; i < size; i++) input.map[i] = (uint8_t)(i * 11 + 3);
    memset(output.map, 0, size);
    image_t original = make_image(4, 4, 1), scaled = make_image(host, host, 1), restored = make_image(4, 4, 1);
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier(cb, original.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1);
    VkBufferImageCopy copy = {0, 0, 0, {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, {0, 0, 0}, {4, 4, 1}};
    vkCmdCopyBufferToImage(cb, input.buffer, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &copy);
    image_barrier(cb, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1);
    vkr_rescale_image_record(cb, original.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 4, 4,
                             scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, host, host, VK_IMAGE_ASPECT_COLOR_BIT);
    image_barrier(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1);
    image_barrier(cb, restored.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1);
    vkr_rescale_image_record(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, host, host,
                             restored.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 4, 4, VK_IMAGE_ASPECT_COLOR_BIT);
    image_barrier(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1);
    vkCmdCopyImageToBuffer(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, output.buffer, 1, &copy);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    CHECK(memcmp(input.map, output.map, size) == 0);
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    free_image(&original); free_image(&scaled); free_image(&restored); free_buffer(&input); free_buffer(&output);
}

static void run_depth_resize_case(VkPhysicalDevice physical, VkQueue queue, VkCommandPool pool) {
    const VkFormat format = VK_FORMAT_D32_SFLOAT_S8_UINT;
    const VkImageAspectFlags aspects = VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT;
    VkFormatProperties props; vkGetPhysicalDeviceFormatProperties(physical, format, &props);
    VkFormatFeatureFlags needed = VK_FORMAT_FEATURE_BLIT_SRC_BIT | VK_FORMAT_FEATURE_BLIT_DST_BIT;
    if ((props.optimalTilingFeatures & needed) != needed) { puts("SKIP: depth/stencil blit unsupported"); return; }
    buffer_t input = make_buffer(80), output = make_buffer(80);
    for (uint32_t i = 0; i < 16; i++) { float depth = (float)i / 16.0f; memcpy(input.map + 4 * i, &depth, 4); input.map[64 + i] = (uint8_t)(i * 13); }
    memset(output.map, 0, 80);
    image_t original = make_image_format(4, 4, 1, format), scaled = make_image_format(8, 8, 1, format), restored = make_image_format(4, 4, 1, format);
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier_aspects(cb, original.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    VkBufferImageCopy copy[2] = {
        {0, 0, 0, {VK_IMAGE_ASPECT_DEPTH_BIT, 0, 0, 1}, {0, 0, 0}, {4, 4, 1}},
        {64, 0, 0, {VK_IMAGE_ASPECT_STENCIL_BIT, 0, 0, 1}, {0, 0, 0}, {4, 4, 1}}
    };
    vkCmdCopyBufferToImage(cb, input.buffer, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 2, copy);
    image_barrier_aspects(cb, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    image_barrier_aspects(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    vkr_rescale_image_record(cb, original.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 4, 4,
                             scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 8, 8, aspects);
    image_barrier_aspects(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    image_barrier_aspects(cb, restored.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    vkr_rescale_image_record(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 8, 8,
                             restored.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 4, 4, aspects);
    image_barrier_aspects(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    vkCmdCopyImageToBuffer(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, output.buffer, 2, copy);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    CHECK(memcmp(input.map, output.map, 80) == 0);
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    free_image(&original); free_image(&scaled); free_image(&restored); free_buffer(&input); free_buffer(&output);
}

static void run_depth_integer_resize_case(VkPhysicalDevice physical, VkQueue queue, VkCommandPool pool) {
    const VkFormat format = VK_FORMAT_D32_SFLOAT_S8_UINT;
    const VkImageAspectFlags aspects = VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT;
    VkFormatFeatureFlags needed = VK_FORMAT_FEATURE_BLIT_SRC_BIT | VK_FORMAT_FEATURE_BLIT_DST_BIT;
    VkFormatProperties props;
    vkGetPhysicalDeviceFormatProperties(physical, VK_FORMAT_R8_UINT, &props);
    CHECK((props.optimalTilingFeatures & needed) == needed);
    vkGetPhysicalDeviceFormatProperties(physical, VK_FORMAT_R32_UINT, &props);
    CHECK((props.optimalTilingFeatures & needed) == needed);
    buffer_t input = make_buffer(80), output = make_buffer(80), scratch = make_buffer(8 * 8 * 4);
    for (uint32_t i = 0; i < 16; i++) {
        float depth = (float)i / 16.0f;
        memcpy(input.map + 4 * i, &depth, 4);
        input.map[64 + i] = (uint8_t)(i * 13);
    }
    memset(output.map, 0, 80);
    image_t original = make_image_format(4, 4, 1, format), scaled = make_image_format(8, 8, 1, format);
    image_t restored = make_image_format(4, 4, 1, format);
    image_t a[4] = {make_image_format(4, 4, 1, VK_FORMAT_R32_UINT), make_image_format(8, 8, 1, VK_FORMAT_R32_UINT),
                    make_image_format(4, 4, 1, VK_FORMAT_R8_UINT), make_image_format(8, 8, 1, VK_FORMAT_R8_UINT)};
    image_t b[4] = {make_image_format(8, 8, 1, VK_FORMAT_R32_UINT), make_image_format(4, 4, 1, VK_FORMAT_R32_UINT),
                    make_image_format(8, 8, 1, VK_FORMAT_R8_UINT), make_image_format(4, 4, 1, VK_FORMAT_R8_UINT)};
    vkr_depth_scale_plane up[] = {{a[0].image, a[1].image, VK_IMAGE_ASPECT_DEPTH_BIT}, {a[2].image, a[3].image, VK_IMAGE_ASPECT_STENCIL_BIT}};
    vkr_depth_scale_plane down[] = {{b[0].image, b[1].image, VK_IMAGE_ASPECT_DEPTH_BIT}, {b[2].image, b[3].image, VK_IMAGE_ASPECT_STENCIL_BIT}};
    VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
    VkCommandBuffer cb; CHECK(vkAllocateCommandBuffers(dev, &ai, &cb) == VK_SUCCESS);
    VkCommandBufferBeginInfo bi = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL};
    CHECK(vkBeginCommandBuffer(cb, &bi) == VK_SUCCESS);
    image_barrier_aspects(cb, original.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    VkBufferImageCopy copy[2] = {
        {0, 0, 0, {VK_IMAGE_ASPECT_DEPTH_BIT, 0, 0, 1}, {0, 0, 0}, {4, 4, 1}},
        {64, 0, 0, {VK_IMAGE_ASPECT_STENCIL_BIT, 0, 0, 1}, {0, 0, 0}, {4, 4, 1}}
    };
    vkCmdCopyBufferToImage(cb, input.buffer, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 2, copy);
    image_barrier_aspects(cb, original.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    image_barrier_aspects(cb, scaled.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    vkr_depth_scale_record(cb, original.image, scaled.image, 4, 4, 8, 8, scratch.buffer, up, 2);
    image_barrier_aspects(cb, scaled.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    image_barrier_aspects(cb, restored.image, VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, aspects);
    vkr_depth_scale_record(cb, scaled.image, restored.image, 8, 8, 4, 4, scratch.buffer, down, 2);
    image_barrier_aspects(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, 1, aspects);
    vkCmdCopyImageToBuffer(cb, restored.image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, output.buffer, 2, copy);
    VkMemoryBarrier2 memory = {VK_STRUCTURE_TYPE_MEMORY_BARRIER_2, NULL, VK_PIPELINE_STAGE_2_COPY_BIT, VK_ACCESS_2_TRANSFER_WRITE_BIT,
                               VK_PIPELINE_STAGE_2_HOST_BIT, VK_ACCESS_2_HOST_READ_BIT};
    VkDependencyInfo dependency = {VK_STRUCTURE_TYPE_DEPENDENCY_INFO, NULL, 0, 1, &memory, 0, NULL, 0, NULL};
    vkCmdPipelineBarrier2(cb, &dependency);
    CHECK(vkEndCommandBuffer(cb) == VK_SUCCESS);
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cb, 0, NULL};
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE) == VK_SUCCESS);
    CHECK(vkQueueWaitIdle(queue) == VK_SUCCESS);
    CHECK(memcmp(input.map, output.map, 80) == 0);
    vkFreeCommandBuffers(dev, pool, 1, &cb);
    for (unsigned i = 0; i < 4; i++) { free_image(&a[i]); free_image(&b[i]); }
    free_image(&original); free_image(&scaled); free_image(&restored);
    free_buffer(&input); free_buffer(&output); free_buffer(&scratch);
}

int main(int argc, char **argv) {
    const char *layer = "VK_LAYER_KHRONOS_validation", *extension = VK_EXT_DEBUG_UTILS_EXTENSION_NAME;
    VkApplicationInfo app = {VK_STRUCTURE_TYPE_APPLICATION_INFO, NULL, "scaled transfer test", 1, "test", 1, VK_API_VERSION_1_3};
    VkDebugUtilsMessengerCreateInfoEXT debug = {VK_STRUCTURE_TYPE_DEBUG_UTILS_MESSENGER_CREATE_INFO_EXT, NULL, 0,
        VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT, VK_DEBUG_UTILS_MESSAGE_TYPE_GENERAL_BIT_EXT | VK_DEBUG_UTILS_MESSAGE_TYPE_VALIDATION_BIT_EXT |
        VK_DEBUG_UTILS_MESSAGE_TYPE_PERFORMANCE_BIT_EXT, debug_message, NULL};
    VkValidationFeatureEnableEXT feature = VK_VALIDATION_FEATURE_ENABLE_SYNCHRONIZATION_VALIDATION_EXT;
    VkValidationFeaturesEXT validation = {VK_STRUCTURE_TYPE_VALIDATION_FEATURES_EXT, &debug, 1, &feature, 0, NULL};
    VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, &validation, 0, &app, 1, &layer, 1, &extension};
#ifdef VKR_TEST_NO_VALIDATION
    ici.pNext = NULL; ici.enabledLayerCount = 0; ici.ppEnabledLayerNames = NULL;
#endif
    VkInstance instance; CHECK(vkCreateInstance(&ici, NULL, &instance) == VK_SUCCESS);
    PFN_vkCreateDebugUtilsMessengerEXT create_debug = (PFN_vkCreateDebugUtilsMessengerEXT)vkGetInstanceProcAddr(instance, "vkCreateDebugUtilsMessengerEXT");
    PFN_vkDestroyDebugUtilsMessengerEXT destroy_debug = (PFN_vkDestroyDebugUtilsMessengerEXT)vkGetInstanceProcAddr(instance, "vkDestroyDebugUtilsMessengerEXT");
    CHECK(create_debug && destroy_debug);
    VkDebugUtilsMessengerEXT messenger; CHECK(create_debug(instance, &debug, NULL, &messenger) == VK_SUCCESS);
    uint32_t n = 0; CHECK(vkEnumeratePhysicalDevices(instance, &n, NULL) == VK_SUCCESS && n);
    VkPhysicalDevice *devices = calloc(n, sizeof *devices); CHECK(devices);
    CHECK(vkEnumeratePhysicalDevices(instance, &n, devices) == VK_SUCCESS);
    uint32_t vendor = argc > 1 ? (uint32_t)strtoul(argv[1], NULL, 0) : 0x10de;
    VkPhysicalDevice physical = VK_NULL_HANDLE;
    for (uint32_t i = 0; i < n; i++) { VkPhysicalDeviceProperties prop; vkGetPhysicalDeviceProperties(devices[i], &prop); if (prop.vendorID == vendor) { physical = devices[i]; break; } }
    CHECK(physical != VK_NULL_HANDLE);
    free(devices);
    VkPhysicalDeviceProperties prop; vkGetPhysicalDeviceProperties(physical, &prop); printf("GPU: %s\n", prop.deviceName);
    vkGetPhysicalDeviceMemoryProperties(physical, &memories);
    n = 0; vkGetPhysicalDeviceQueueFamilyProperties(physical, &n, NULL); CHECK(n);
    VkQueueFamilyProperties *families = calloc(n, sizeof *families); CHECK(families);
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &n, families);
    uint32_t family = 0; while (family < n && !(families[family].queueFlags & VK_QUEUE_GRAPHICS_BIT)) family++;
    free(families); CHECK(family < n);
    float priority = 1.0f;
    VkDeviceQueueCreateInfo qci = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, NULL, 0, family, 1, &priority};
    VkPhysicalDeviceVulkan13Features f13 = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES}; f13.synchronization2 = VK_TRUE;
    VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, &f13, 0, 1, &qci, 0, NULL, 0, NULL, NULL};
    CHECK(vkCreateDevice(physical, &dci, NULL, &dev) == VK_SUCCESS);
    VkQueue queue; vkGetDeviceQueue(dev, family, 0, &queue);
    VkCommandPoolCreateInfo pci = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, NULL, VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, family};
    VkCommandPool pool; CHECK(vkCreateCommandPool(dev, &pci, NULL, &pool) == VK_SUCCESS);
    run_case(queue, pool, 8, 0);
    run_case(queue, pool, 6, 0);
    run_case(queue, pool, 8, 1);
    run_fractional_partial_download(queue, pool);
    run_fractional_partial_upload(queue, pool);
    run_resize_case(queue, pool, 8);
    run_resize_case(queue, pool, 6);
    run_depth_resize_case(physical, queue, pool);
    run_depth_integer_resize_case(physical, queue, pool);
    vkDestroyCommandPool(dev, pool, NULL);
    vkDestroyDevice(dev, NULL);
    destroy_debug(instance, messenger, NULL); vkDestroyInstance(instance, NULL);
    CHECK(errors == 0);
    puts("PASS: scaled Vulkan image resize and buffer transfers with synchronization validation");
    return 0;
}
