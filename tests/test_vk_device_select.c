#include <assert.h>
#include <string.h>
#include "../runtime/nvn/vk/vk_device_select.h"

int main(void) {
    VkPhysicalDeviceProperties gpu = {0}, integrated = {0}, cpu = {0}, other = {0};
    gpu.deviceType = VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU;
    integrated.deviceType = VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU;
    cpu.deviceType = VK_PHYSICAL_DEVICE_TYPE_CPU;
    other.deviceType = VK_PHYSICAL_DEVICE_TYPE_OTHER;
    strcpy(gpu.deviceName, "Example GPU");
    strcpy(cpu.deviceName, "Software driver");
    assert(vk_device_is_hardware(&gpu));
    assert(vk_device_is_hardware(&integrated));
    assert(!vk_device_is_hardware(&cpu));
    assert(!vk_device_is_hardware(&other));
    assert(vk_device_matches("0", 0, &gpu));
    assert(!vk_device_matches("1", 1, &cpu));
    assert(vk_device_matches("GPU", 0, &gpu));
    assert(!vk_device_matches("Software", 1, &cpu));
    return 0;
}
