/*
 * Gives SDL the controllers that helper/controller.c keeps for Couchlane.
 *
 * SDL has a place for one additional source of controllers, whose devices come before the ones it finds
 * by itself. scripts/build_sdl_macos.sh puts this file there, under the name that SDL expects. Without
 * the helper there are no additional controllers, and SDL works as usual.
 */

#include "protocol.h"

#include <pthread.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>

#define PACKETS 64
#define PATH_START "couchlane-controller:"

static struct {
    bool present;
    /* Changes with every controller, so that a new one is not taken for the previous one. */
    unsigned int generation;
    ControllerDescription description;
    struct {
        uint16_t length;
        uint8_t data[MAX_PACKET];
    } packets[PACKETS];
    unsigned int first, count;
} helped[MAX_CONTROLLERS];

static pthread_mutex_t helper_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t helper_news = PTHREAD_COND_INITIALIZER;
static pthread_once_t helper_once = PTHREAD_ONCE_INIT;
static int helper = -1;
static bool helper_answered;

struct DRIVER_hid_device_ {
    unsigned int controller, generation;
    bool nonblocking;
    struct hid_device_info info;
};

static void *helper_reader(void *unused)
{
    static uint8_t packet[MAX_PACKET];
    MessageHeader header;
    bool connected;
    (void)unused;
    do {
        connected = receive_message(helper, &header, packet);
        pthread_mutex_lock(&helper_lock);
        if (!connected) {
            for (int i = 0; i < MAX_CONTROLLERS; ++i) {
                helped[i].present = false;
            }
            ++SDL_HIDAPI_discovery.m_unDeviceChangeCounter;
        } else if (header.controller < MAX_CONTROLLERS) {
            unsigned int i = header.controller;
            if (header.type == MESSAGE_ADDED && header.length == sizeof(ControllerDescription)) {
                SDL_memcpy(&helped[i].description, packet, sizeof(ControllerDescription));
                helped[i].present = true;
                ++helped[i].generation;
                helped[i].first = helped[i].count = 0;
                ++SDL_HIDAPI_discovery.m_unDeviceChangeCounter;
            } else if (header.type == MESSAGE_REMOVED) {
                helped[i].present = false;
                ++SDL_HIDAPI_discovery.m_unDeviceChangeCounter;
            } else if (header.type == MESSAGE_PACKET && helped[i].present) {
                if (helped[i].count == PACKETS) {
                    /* The newest ones tell what is pressed now. */
                    helped[i].first = (helped[i].first + 1) % PACKETS;
                    --helped[i].count;
                }
                unsigned int slot = (helped[i].first + helped[i].count++) % PACKETS;
                helped[i].packets[slot].length = header.length;
                SDL_memcpy(helped[i].packets[slot].data, packet, header.length);
            }
        }
        helper_answered = true;
        pthread_cond_broadcast(&helper_news);
        pthread_mutex_unlock(&helper_lock);
    } while (connected);
    return NULL;
}

static bool wait_for_helper(int milliseconds)
{
    struct timespec end;
    clock_gettime(CLOCK_REALTIME, &end);
    end.tv_nsec += (milliseconds % 1000) * 1000000L;
    end.tv_sec += milliseconds / 1000 + end.tv_nsec / 1000000000L;
    end.tv_nsec %= 1000000000L;
    return pthread_cond_timedwait(&helper_news, &helper_lock, &end) == 0;
}

static void helper_connect(void)
{
    struct sockaddr_un address = { .sun_family = AF_UNIX, .sun_path = CONTROLLER_SOCKET };
    pthread_t thread;
    int yes = 1;
    helper = socket(AF_UNIX, SOCK_STREAM, 0);
    if (helper < 0) {
        return;
    }
    fcntl(helper, F_SETFD, FD_CLOEXEC);
    setsockopt(helper, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof(yes));
    if (connect(helper, (struct sockaddr *)&address, sizeof(address)) < 0 || pthread_create(&thread, NULL, helper_reader, NULL) != 0) {
        close(helper);
        helper = -1;
        return;
    }
    pthread_detach(thread);
    /* Usually there is one, and a game that starts now should see it at once. */
    pthread_mutex_lock(&helper_lock);
    while (!helper_answered && wait_for_helper(2500)) {
    }
    pthread_mutex_unlock(&helper_lock);
}

static void helper_describe(unsigned int i, struct hid_device_info *info)
{
    char path[64];
    SDL_zerop(info);
    SDL_snprintf(path, sizeof(path), PATH_START "%u:%u", i, helped[i].generation);
    info->path = SDL_strdup(path);
    info->vendor_id = helped[i].description.vendor;
    info->product_id = helped[i].description.product;
    info->release_number = helped[i].description.release;
    info->interface_number = 0;
    info->interface_class = 255;
    info->interface_subclass = helped[i].description.subclass;
    info->interface_protocol = helped[i].description.protocol;
    info->bus_type = HID_API_BUS_USB;
}

static void DRIVER_hid_free_enumeration(struct hid_device_info *devs)
{
    while (devs) {
        struct hid_device_info *next = devs->next;
        SDL_free(devs->path);
        SDL_free(devs);
        devs = next;
    }
}

static struct hid_device_info *DRIVER_hid_enumerate(unsigned short vendor_id, unsigned short product_id)
{
    struct hid_device_info *devs = NULL;
    pthread_once(&helper_once, helper_connect);
    pthread_mutex_lock(&helper_lock);
    for (unsigned int i = 0; i < MAX_CONTROLLERS; ++i) {
        struct hid_device_info *info;
        if (!helped[i].present || (vendor_id && vendor_id != helped[i].description.vendor) || (product_id && product_id != helped[i].description.product)) {
            continue;
        }
        info = (struct hid_device_info *)SDL_malloc(sizeof(*info));
        if (info) {
            helper_describe(i, info);
            info->next = devs;
            devs = info;
        }
    }
    pthread_mutex_unlock(&helper_lock);
    return devs;
}

static DRIVER_hid_device *DRIVER_hid_open_path(const char *path)
{
    DRIVER_hid_device *device = NULL;
    unsigned int controller, generation;
    if (SDL_sscanf(path, PATH_START "%u:%u", &controller, &generation) != 2 || controller >= MAX_CONTROLLERS) {
        return NULL;
    }
    pthread_mutex_lock(&helper_lock);
    if (helped[controller].present && helped[controller].generation == generation) {
        device = (DRIVER_hid_device *)SDL_calloc(1, sizeof(*device));
        if (device) {
            device->controller = controller;
            device->generation = generation;
            helper_describe(controller, &device->info);
        }
    }
    pthread_mutex_unlock(&helper_lock);
    return device;
}

static DRIVER_hid_device *DRIVER_hid_open(unsigned short vendor_id, unsigned short product_id, const wchar_t *serial_number)
{
    struct hid_device_info *devs = DRIVER_hid_enumerate(vendor_id, product_id);
    DRIVER_hid_device *device = devs && !serial_number ? DRIVER_hid_open_path(devs->path) : NULL;
    DRIVER_hid_free_enumeration(devs);
    return device;
}

static void DRIVER_hid_close(DRIVER_hid_device *device)
{
    if (device) {
        SDL_free(device->info.path);
        SDL_free(device);
    }
}

/* With the lock. */
static bool helper_has(DRIVER_hid_device *device)
{
    return helped[device->controller].present && helped[device->controller].generation == device->generation;
}

static int DRIVER_hid_write(DRIVER_hid_device *device, const unsigned char *data, size_t length)
{
    bool sent;
    if (!length || length > MAX_PACKET) {
        return -1;
    }
    pthread_mutex_lock(&helper_lock);
    sent = helper_has(device) && send_message(helper, MESSAGE_PACKET, (uint8_t)device->controller, data, (uint16_t)length);
    pthread_mutex_unlock(&helper_lock);
    return sent ? (int)length : -1;
}

static int DRIVER_hid_read_timeout(DRIVER_hid_device *device, unsigned char *data, size_t length, int milliseconds)
{
    unsigned int i = device->controller;
    int result = 0;
    Uint64 end = SDL_GetTicks() + (milliseconds > 0 ? (Uint64)milliseconds : 0);
    pthread_mutex_lock(&helper_lock);
    while (helper_has(device) && !helped[i].count) {
        Uint64 now = SDL_GetTicks();
        if (milliseconds >= 0 && now >= end) {
            break;
        }
        wait_for_helper(milliseconds < 0 ? 1000 : (int)(end - now));
    }
    if (!helper_has(device)) {
        result = -1;
    } else if (helped[i].count) {
        unsigned int slot = helped[i].first;
        result = (int)SDL_min(length, helped[i].packets[slot].length);
        SDL_memcpy(data, helped[i].packets[slot].data, result);
        helped[i].first = (slot + 1) % PACKETS;
        --helped[i].count;
    }
    pthread_mutex_unlock(&helper_lock);
    return result;
}

static int DRIVER_hid_read(DRIVER_hid_device *device, unsigned char *data, size_t length)
{
    return DRIVER_hid_read_timeout(device, data, length, device->nonblocking ? 0 : -1);
}

static int DRIVER_hid_set_nonblocking(DRIVER_hid_device *device, int nonblock)
{
    device->nonblocking = nonblock != 0;
    return 0;
}

/* These controllers have no reports of this kind, and their driver in SDL knows their names. */
static int DRIVER_hid_send_feature_report(DRIVER_hid_device *device, const unsigned char *data, size_t length) { return -1; }
static int DRIVER_hid_get_feature_report(DRIVER_hid_device *device, unsigned char *data, size_t length) { return -1; }
static int DRIVER_hid_get_input_report(DRIVER_hid_device *device, unsigned char *data, size_t length) { return -1; }
static int DRIVER_hid_get_report_descriptor(DRIVER_hid_device *device, unsigned char *buf, size_t buf_size) { return -1; }
static int DRIVER_hid_get_manufacturer_string(DRIVER_hid_device *device, wchar_t *string, size_t maxlen) { return -1; }
static int DRIVER_hid_get_product_string(DRIVER_hid_device *device, wchar_t *string, size_t maxlen) { return -1; }
static int DRIVER_hid_get_serial_number_string(DRIVER_hid_device *device, wchar_t *string, size_t maxlen) { return -1; }
static int DRIVER_hid_get_indexed_string(DRIVER_hid_device *device, int string_index, wchar_t *string, size_t maxlen) { return -1; }
static struct hid_device_info *DRIVER_hid_get_device_info(DRIVER_hid_device *device) { return &device->info; }
static const wchar_t *DRIVER_hid_error(DRIVER_hid_device *device) { return L"The controller is gone"; }

#undef PACKETS
#undef PATH_START
