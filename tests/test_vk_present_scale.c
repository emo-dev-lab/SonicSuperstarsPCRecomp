/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/vk/vk_internal.h"
#define InitOnceExecuteOnce(once, callback, param, context) TRUE
#include "../runtime/nvn/vk/gfx_vk.c"
#include <assert.h>

vk_device g_vk;
static int conflict, step;
static HANDLE started;

int vkt_scale_experimental(void) { return 1; }
int vkt_scale_alias_conflict(const tex_t *t) { assert(t && step == 0); return conflict; }
VkCommandBuffer vk_once_begin(void) { assert(step++ == 0); return (VkCommandBuffer)(uintptr_t)1; }
int vkt_scale_demote_all(void) { assert(step++ == 1); return 1; }
int vk_once_end(VkCommandBuffer cb) { assert(cb == (VkCommandBuffer)(uintptr_t)1 && step++ == 2); return 0; }
vkt_image *vkt_resolve(const tex_t *t) { assert(t && step == (conflict ? 3 : 0)); step++; return NULL; }
void vks_shot_present(const tex_t *t, uint64_t frame, const int crop[4]) { (void)t; (void)frame; (void)crop; step++; }
uint64_t vkp_enqueue(uint64_t serial, double period, uint64_t wait, const int crop[4], int flip) {
    (void)period; (void)wait; (void)crop; (void)flip;
    assert(serial == 7 && step == (conflict ? 5 : 2)); step++; return 42;
}
void vkc_start(void) {}
void vkc_gate(uint64_t frame) { (void)frame; }
void vkm_frame_tick(uint64_t frame) { (void)frame; }
void vkt_frame(uint64_t frame) { (void)frame; }
void vkr_frame(uint64_t frame) { (void)frame; }
void vkf_frame(uint64_t frame) { (void)frame; }
void vks_stats(uint64_t *a, uint64_t *b, uint64_t *c, uint64_t *d) { *a = *b = *c = *d = 0; }
void vkpc_stats(uint64_t *a, uint64_t *b, uint64_t *c, uint64_t *d) { *a = *b = *c = *d = 0; }
void vkr_stats(vkr_stats_t *s) { memset(s, 0, sizeof *s); }
void nxrt_logf(const char *fmt, ...) { (void)fmt; }
_Noreturn void nxrt_die(const char *fmt, ...) { (void)fmt; abort(); }
void vks_begin(void) {}
uint64_t vks_commit(void) { return 1; }
void vkt_in_submission(void) {}
void vkr_sub_begin(void) {}
void vkr_sub_end(void) {}
static DWORD WINAPI submit_thread(void *arg) {
    (void)arg; SetEvent(started); gfx_sub_begin(); gfx_sub_commit(); return 0;
}

int main(void) {
    tex_t t = {0}; t.serial = 7;
    conflict = 1; assert(gfx_present(&t, 0, NULL) == 42 && step == 6);
    conflict = 0; step = 0; assert(gfx_present(&t, 0, NULL) == 42 && step == 3);

    started = CreateEventA(NULL, TRUE, FALSE, NULL); assert(started);
    AcquireSRWLockExclusive(&g_scale_replay_lock);
    HANDLE th = CreateThread(NULL, 0, submit_thread, NULL, 0, NULL);
    assert(th && WaitForSingleObject(started, 5000) == WAIT_OBJECT_0);
    assert(WaitForSingleObject(th, 100) == WAIT_TIMEOUT);
    ReleaseSRWLockExclusive(&g_scale_replay_lock);
    assert(WaitForSingleObject(th, 5000) == WAIT_OBJECT_0);
    CloseHandle(th); CloseHandle(started);
    puts("PASS: Vulkan presentation alias transition and replay exclusion");
    return 0;
}
