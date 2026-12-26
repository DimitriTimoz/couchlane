/*
 * Keeps wired Xbox controllers for Couchlane while a stream is open on a Mac.
 *
 * macOS has no driver for many of these controllers, so applications talk to them over USB, and the
 * first one keeps a controller for itself: every browser does, and every application made with one.
 * Only an administrator can take a USB device back, and macOS then refuses it to everybody else. So this
 * program also carries the packets between the controller and the player.
 *
 * launchd starts it as root when the player connects to its socket, which is then its standard input and
 * output. It gives the controllers back when the connection ends, and touches no other device.
 */

#include "protocol.h"

#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/usb/IOUSBLib.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <string.h>
#include <sys/file.h>

#define LOCK "/var/run/couchlane-controller.lock"
#define LOOK_MS 200
/* macOS restarts a device that is taken. For this long, it may still be the one from before. */
#define RESTART_MS 1000
#define OPEN_MS 1500

typedef IOUSBDeviceInterface320 **Device;
typedef IOUSBInterfaceInterface300 **Interface;

static struct Controller {
    bool used;
    uint8_t number;
    uint32_t location;
    Device device;
    Interface interface;
    uint8_t input, output;
    uint16_t input_size;
    pthread_t reader;
    atomic_bool gone;
} controllers[MAX_CONTROLLERS];

static pthread_mutex_t sending = PTHREAD_MUTEX_INITIALIZER;

static uint64_t clock_ms(void) { return clock_gettime_nsec_np(CLOCK_MONOTONIC) / 1000000; }

static void tell(uint8_t type, uint8_t number, const void *data, uint16_t length) {
    pthread_mutex_lock(&sending);
    /* When the player has left, the main loop finds out. */
    (void)send_message(STDOUT_FILENO, type, number, data, length);
    pthread_mutex_unlock(&sending);
}

/* --- Finding controllers --- */

static int64_t number_of(io_service_t service, CFStringRef key) {
    int64_t value = -1;
    CFTypeRef found = IORegistryEntrySearchCFProperty(service, kIOServicePlane, key, kCFAllocatorDefault, kIORegistryIterateRecursively | kIORegistryIterateParents);
    if (found && CFGetTypeID(found) == CFNumberGetTypeID()) CFNumberGetValue(found, kCFNumberSInt64Type, &value);
    if (found) CFRelease(found);
    return value;
}

/* The interface of the buttons: Xbox One and newer, then Xbox 360. */
static bool is_controller(io_service_t interface) {
    if (number_of(interface, CFSTR("bInterfaceNumber")) != 0 || number_of(interface, CFSTR("bInterfaceClass")) != 255) return false;
    int64_t subclass = number_of(interface, CFSTR("bInterfaceSubClass")), protocol = number_of(interface, CFSTR("bInterfaceProtocol"));
    return (subclass == 71 && protocol == 208) || (subclass == 93 && protocol == 1);
}

/* A driver of macOS already shares this controller with everybody. Applications are "user clients". */
static bool has_driver(io_service_t interface) {
    io_iterator_t children = 0;
    bool driver = false;
    if (IORegistryEntryGetChildIterator(interface, kIOServicePlane, &children) != KERN_SUCCESS) return false;
    for (io_service_t child; (child = IOIteratorNext(children)); IOObjectRelease(child)) driver = driver || !IOObjectConformsTo(child, "IOUserClient");
    IOObjectRelease(children);
    return driver;
}

/* The first service of this class at a place on the USB bus. A device keeps its place when it starts again. */
static io_service_t at_location(const char *class, uint32_t location) {
    io_iterator_t found = 0;
    io_service_t service = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching(class), &found) != KERN_SUCCESS) return 0;
    while ((service = IOIteratorNext(found))) {
        if ((uint32_t)number_of(service, CFSTR("locationID")) == location && (!strcmp(class, "IOUSBHostDevice") || is_controller(service))) break;
        IOObjectRelease(service);
    }
    IOObjectRelease(found);
    return service;
}

static void *plugin_of(io_service_t service, CFUUIDRef type, CFUUIDRef kind) {
    IOCFPlugInInterface **plugin = NULL;
    void *result = NULL;
    SInt32 score;
    if (IOCreatePlugInInterfaceForService(service, type, kIOCFPlugInInterfaceID, &plugin, &score) != kIOReturnSuccess || !plugin) return NULL;
    (*plugin)->QueryInterface(plugin, CFUUIDGetUUIDBytes(kind), &result);
    IODestroyPlugInInterface(plugin);
    return result;
}

/* ``id`` receives a number that changes when the device starts again. */
static Device device_at(uint32_t location, uint64_t *id) {
    io_service_t service = at_location("IOUSBHostDevice", location);
    if (!service) return NULL;
    IORegistryEntryGetRegistryEntryID(service, id);
    Device device = plugin_of(service, kIOUSBDeviceUserClientTypeID, kIOUSBDeviceInterfaceID320);
    IOObjectRelease(service);
    return device;
}

/* --- One controller --- */

static void *read_controller(void *data) {
    struct Controller *controller = data;
    uint8_t packet[MAX_PACKET];
    for (int failures = 0; failures < 5;) {
        UInt32 length = controller->input_size;
        IOReturn result = (*controller->interface)->ReadPipe(controller->interface, controller->input, packet, &length);
        if (result == kIOReturnSuccess) {
            failures = 0;
            if (length) tell(MESSAGE_PACKET, controller->number, packet, (uint16_t)length);
        } else if (result == kIOReturnAborted || result == kIOReturnNoDevice || result == kIOReturnNotOpen) {
            break;
        } else {
            failures++;
            (*controller->interface)->ClearPipeStallBothEnds(controller->interface, controller->input);
        }
    }
    controller->gone = true;
    return NULL;
}

static bool find_pipes(struct Controller *controller) {
    UInt8 count = 0;
    (*controller->interface)->GetNumEndpoints(controller->interface, &count);
    for (UInt8 pipe = 1; pipe <= count; pipe++) {
        UInt8 direction, endpoint, type, interval;
        UInt16 size;
        if ((*controller->interface)->GetPipeProperties(controller->interface, pipe, &direction, &endpoint, &type, &size, &interval) != kIOReturnSuccess || type != kUSBInterrupt) continue;
        if (direction == kUSBIn && !controller->input && size && size <= MAX_PACKET) {
            controller->input = pipe;
            controller->input_size = size;
        } else if (direction == kUSBOut && !controller->output) {
            controller->output = pipe;
        }
    }
    return controller->input && controller->output;
}

static void close_controller(struct Controller *controller, bool give_back) {
    if (controller->interface) {
        (*controller->interface)->USBInterfaceClose(controller->interface);
        (*controller->interface)->Release(controller->interface);
    }
    if (controller->device) {
        if (give_back) (*controller->device)->USBDeviceReEnumerate(controller->device, kUSBReEnumerateReleaseDeviceMask);
        (*controller->device)->USBDeviceClose(controller->device);
        (*controller->device)->Release(controller->device);
    }
    memset(controller, 0, sizeof *controller);
}

/* Take the device from whoever has it. An application can be faster, so the caller tries again. */
static bool open_controller(struct Controller *controller, uint32_t location) {
    uint64_t before = 0, now = 0;
    Device device = device_at(location, &before);
    if (!device) return false;
    IOReturn taken = (*device)->USBDeviceReEnumerate(device, kUSBReEnumerateCaptureDeviceMask);
    (*device)->Release(device);
    if (taken != kIOReturnSuccess) return false;

    controller->location = location;
    bool configured = false;
    for (uint64_t start = clock_ms(), passed; !controller->interface && (passed = clock_ms() - start) < OPEN_MS;) {
        usleep(10000);
        if (!controller->device) {
            if (!(device = device_at(location, &now))) continue;
            /* It is still there for a moment before it starts again, and would be lost at once. */
            if (now == before && passed < RESTART_MS) {
                (*device)->Release(device);
                continue;
            }
            if ((*device)->USBDeviceOpen(device) != kIOReturnSuccess) {
                (*device)->Release(device);
                continue;
            }
            controller->device = device;
        }
        io_service_t service = at_location("IOUSBHostInterface", location);
        if (!service) {
            if (!configured && passed > RESTART_MS + 200) configured = (*controller->device)->SetConfiguration(controller->device, 1) == kIOReturnSuccess;
            continue;
        }
        Interface interface = plugin_of(service, kIOUSBInterfaceUserClientTypeID, kIOUSBInterfaceInterfaceID300);
        IOObjectRelease(service);
        if (!interface) continue;
        if ((*interface)->USBInterfaceOpen(interface) == kIOReturnSuccess) controller->interface = interface;
        else (*interface)->Release(interface);
    }
    ControllerDescription description = { 0 };
    if (!controller->interface || !find_pipes(controller)) {
        close_controller(controller, false);
        return false;
    }
    (*controller->device)->GetDeviceVendor(controller->device, &description.vendor);
    (*controller->device)->GetDeviceProduct(controller->device, &description.product);
    (*controller->device)->GetDeviceReleaseNumber(controller->device, &description.release);
    (*controller->interface)->GetInterfaceSubClass(controller->interface, &description.subclass);
    (*controller->interface)->GetInterfaceProtocol(controller->interface, &description.protocol);
    controller->number = (uint8_t)(controller - controllers);
    controller->used = true;
    tell(MESSAGE_ADDED, controller->number, &description, sizeof description);
    if (pthread_create(&controller->reader, NULL, read_controller, controller)) {
        tell(MESSAGE_REMOVED, controller->number, NULL, 0);
        close_controller(controller, true);
        return false;
    }
    return true;
}

/* --- The player --- */

/* Returns whether there is a controller. */
static bool look(void) {
    for (int i = 0; i < MAX_CONTROLLERS; i++) {
        if (!controllers[i].used || !controllers[i].gone) continue;
        pthread_join(controllers[i].reader, NULL);
        tell(MESSAGE_REMOVED, controllers[i].number, NULL, 0);
        close_controller(&controllers[i], false);
    }
    uint32_t places[MAX_CONTROLLERS];
    int count = 0;
    io_iterator_t found = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("IOUSBHostInterface"), &found) != KERN_SUCCESS) return false;
    for (io_service_t interface; (interface = IOIteratorNext(found)); IOObjectRelease(interface)) {
        if (count == MAX_CONTROLLERS || !is_controller(interface) || has_driver(interface)) continue;
        int64_t location = number_of(interface, CFSTR("locationID"));
        if (location >= 0) places[count++] = (uint32_t)location;
    }
    IOObjectRelease(found);
    for (int i = 0; i < count; i++) {
        struct Controller *free = NULL;
        bool known = false;
        for (int j = 0; j < MAX_CONTROLLERS; j++) {
            known = known || (controllers[j].used && controllers[j].location == places[i]);
            if (!controllers[j].used && !free) free = &controllers[j];
        }
        if (!known && free) open_controller(free, places[i]);
    }
    return count > 0;
}

/* Returns false when the player has left. */
static bool listen_to_player(void) {
    uint8_t packet[MAX_PACKET];
    MessageHeader header;
    if (!receive_message(STDIN_FILENO, &header, packet)) return false;
    if (header.type == MESSAGE_PACKET && header.controller < MAX_CONTROLLERS && header.length) {
        struct Controller *controller = &controllers[header.controller];
        if (controller->used && !controller->gone) (*controller->interface)->WritePipe(controller->interface, controller->output, packet, header.length);
    }
    return true;
}

int main(void) {
    signal(SIGPIPE, SIG_IGN);
    /* Two players would take the controllers from each other. */
    int lock = open(LOCK, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB)) return 1;
    /* The player waits for the first message. */
    if (!look()) tell(MESSAGE_REMOVED, 0, NULL, 0);
    for (bool playing = true; playing; look()) {
        struct pollfd player = { .fd = STDIN_FILENO, .events = POLLIN };
        uint64_t next = clock_ms() + LOOK_MS;
        for (uint64_t now; playing && (now = clock_ms()) < next;) {
            if (poll(&player, 1, (int)(next - now)) > 0) playing = listen_to_player();
        }
    }
    for (int i = 0; i < MAX_CONTROLLERS; i++) {
        if (!controllers[i].used) continue;
        (*controllers[i].interface)->AbortPipe(controllers[i].interface, controllers[i].input);
        pthread_join(controllers[i].reader, NULL);
        close_controller(&controllers[i], true);
    }
    return 0;
}
