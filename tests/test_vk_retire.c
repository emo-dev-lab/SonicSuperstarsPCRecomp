/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/vk/vk_internal.h"
#include "../runtime/nvn/vk/vk_dev.c"
#include <assert.h>
#include <stdio.h>

static HANDLE snapshot_ready, snapshot_continue, retire_started, retire_done;
static _Atomic uint64_t sequence, oldest = UINT64_MAX, assigned, completed;
static _Atomic int pause_snapshot = 1, freed;

uint64_t vks_take_seq(void) { return atomic_load(&sequence); }
uint64_t vks_oldest_recording(uint64_t *out) {
    uint64_t value = atomic_load(&oldest);
    *out = atomic_load(&assigned);
    if (atomic_exchange(&pause_snapshot, 0)) {
        SetEvent(snapshot_ready);
        assert(WaitForSingleObject(snapshot_continue, 5000) == WAIT_OBJECT_0);
    }
    return value;
}
static VKAPI_ATTR VkResult VKAPI_CALL timeline_value(VkDevice device, VkSemaphore semaphore, uint64_t *value) {
    (void)device; (void)semaphore; *value = atomic_load(&completed); return VK_SUCCESS;
}
PFN_vkGetSemaphoreCounterValue vkGetSemaphoreCounterValue = timeline_value;
static void release_object(void *arg) { (void)arg; atomic_fetch_add(&freed, 1); }
static DWORD WINAPI poll_thread(void *arg) { (void)arg; vk_retire_poll(); return 0; }
static DWORD WINAPI retire_thread(void *arg) {
    (void)arg;
    atomic_store(&sequence, 1); atomic_store(&oldest, 1);
    SetEvent(retire_started); vk_retire(release_object, NULL); SetEvent(retire_done);
    return 0;
}

int main(void) {
    SetEnvironmentVariableA("NXRT_VK_RETIRE_OLD", NULL);
    g_vk.dev = (VkDevice)(uintptr_t)1; g_vk.tl = (VkSemaphore)(uintptr_t)1;
    snapshot_ready = CreateEventA(NULL, TRUE, FALSE, NULL);
    snapshot_continue = CreateEventA(NULL, TRUE, FALSE, NULL);
    retire_started = CreateEventA(NULL, TRUE, FALSE, NULL);
    retire_done = CreateEventA(NULL, TRUE, FALSE, NULL);
    assert(snapshot_ready && snapshot_continue && retire_started && retire_done);
    HANDLE poll = CreateThread(NULL, 0, poll_thread, NULL, 0, NULL);
    assert(poll && WaitForSingleObject(snapshot_ready, 5000) == WAIT_OBJECT_0);
    HANDLE retire = CreateThread(NULL, 0, retire_thread, NULL, 0, NULL);
    assert(retire && WaitForSingleObject(retire_started, 5000) == WAIT_OBJECT_0);
    WaitForSingleObject(retire_done, 100);
    SetEvent(snapshot_continue);
    assert(WaitForSingleObject(poll, 5000) == WAIT_OBJECT_0);
    assert(WaitForSingleObject(retire, 5000) == WAIT_OBJECT_0);
    assert(atomic_load(&freed) == 0);
    vk_retire_poll(); assert(atomic_load(&freed) == 0);
    atomic_store(&oldest, UINT64_MAX); atomic_store(&assigned, 1); atomic_store(&completed, 1);
    atomic_store(&g_vk.tl_submitted, 1);
    vk_retire_poll(); assert(atomic_load(&freed) == 1);

    atomic_store(&g_vk.presenting, 1); atomic_store(&g_vk.presents, 10);
    vk_retire(release_object, NULL); vk_retire_poll(); assert(atomic_load(&freed) == 1);
    atomic_store(&g_vk.presents, 10 + VK_PRESENT_FRAME_COUNT); vk_retire_poll(); assert(atomic_load(&freed) == 1);
    atomic_store(&g_vk.presents, 11 + VK_PRESENT_FRAME_COUNT); vk_retire_poll(); assert(atomic_load(&freed) == 2);
    CloseHandle(poll); CloseHandle(retire); CloseHandle(snapshot_ready); CloseHandle(snapshot_continue);
    CloseHandle(retire_started); CloseHandle(retire_done);
    puts("PASS: Vulkan retirement snapshot and presentation lifetime");
    return 0;
}
