/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0, see LICENSE.txt and NOTICE.txt.
   Forks and derived works have to keep the credit to SwitchRecomp by MZ Labs and the startup screen. */
#include <assert.h>
#include <dlfcn.h>
#include <stdio.h>
#include "../runtime/nvn/vk/vk_fn.h"

int main(void) {
    /* The game executable exports its symbols for recompiled modules. None of
       these data objects may interpose on the Vulkan loader's functions. */
#define CHECK(n) assert(dlsym(RTLD_DEFAULT, #n) != (void *)&n);
    VKF_GLOBAL(CHECK)
    VKF_INSTANCE(CHECK)
    VKF_INSTANCE_OPT(CHECK)
    VKF_DEVICE(CHECK)
    VKF_DEVICE_OPT(CHECK)
    CHECK(vkGetInstanceProcAddr)
#undef CHECK

    void *lib = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!lib) lib = dlopen("libvulkan.so", RTLD_NOW | RTLD_LOCAL);
    if (!lib) {
        puts("SKIP: Vulkan loader is not installed");
        return 0;
    }
    assert(vkf_load_global() == 0);
    if (vkEnumerateInstanceVersion) {
        uint32_t version = 0;
        assert(vkEnumerateInstanceVersion(&version) == VK_SUCCESS);
        assert(version != 0);
    }
    uint32_t count = 0;
    assert(vkEnumerateInstanceExtensionProperties(NULL, &count, NULL) == VK_SUCCESS);
    dlclose(lib);
    return 0;
}
