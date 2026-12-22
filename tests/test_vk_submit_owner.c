/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/vk/vk_submit.c"
#include <assert.h>
#include <stdio.h>

int main(void) {
    g_slot[0].main = (VkCommandBuffer)(uintptr_t)1;
    g_slot[1].main = (VkCommandBuffer)(uintptr_t)2;
    assert(vks_owned_cb() == VK_NULL_HANDLE);

    g_cur = 0;
    g_cur_tid = GetCurrentThreadId();
    assert(vks_owned_cb() == g_slot[0].main);
    g_cur_tid = 0;
    assert(vks_owned_cb() == VK_NULL_HANDLE);

    t_once = 1;
    assert(vks_owned_cb() == g_slot[1].main);
    t_once = -1;
    g_cur = -1;
    assert(vks_owned_cb() == VK_NULL_HANDLE);
    puts("PASS: Vulkan owned replay and one-shot command buffers");
    return 0;
}
