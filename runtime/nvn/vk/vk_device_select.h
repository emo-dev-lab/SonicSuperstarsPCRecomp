#ifndef SWR_VK_DEVICE_SELECT_H
#define SWR_VK_DEVICE_SELECT_H

#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static int vk_device_is_hardware(const VkPhysicalDeviceProperties* properties){
    return properties->deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU ||
           properties->deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU;
}

static int vk_device_matches(const char* hint, unsigned index, const VkPhysicalDeviceProperties* properties){
    if (!vk_device_is_hardware(properties)) return 0;
    char* end;
    long number = strtol(hint, &end, 10);
    return (!*end && number == (long)index) || (*end && strstr(properties->deviceName, hint));
}

#endif
