/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include "../runtime/nvn/host/nvn_guard.h"
#include "../runtime/nvn/vk/vk_tex.c"
#include <assert.h>
#include <process.h>

int vkc_int(const char *name, int def) {
    assert(!strcmp(name, "internal_scale_experimental"));
    const char *value = getenv("NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL");
    return value ? atoi(value) : def;
}

int main(int argc, char **argv) {
    if (argc > 1) {
        assert(!vkt_scale_experimental());
        return 0;
    }
    _putenv("NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL=");
    assert(vkt_scale_experimental());
    _putenv("NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL=0");
    assert(_spawnl(_P_WAIT, argv[0], argv[0], "disabled", NULL) == 0);
    puts("PASS: Vulkan scaling enabled by default and explicitly disabled");
    return 0;
}
