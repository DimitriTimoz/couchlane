/* What helper/controller.c and the SDL library of the player say to each other over a socket. */

#ifndef COUCHLANE_CONTROLLER_PROTOCOL_H
#define COUCHLANE_CONTROLLER_PROTOCOL_H

#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <sys/types.h>
#include <unistd.h>

#define CONTROLLER_SOCKET "/var/run/couchlane-controller.sock"
#define MAX_CONTROLLERS 8
#define MAX_PACKET 512

enum {
    MESSAGE_ADDED = 'A',   /* from the helper, with a description */
    MESSAGE_REMOVED = 'R', /* from the helper */
    MESSAGE_PACKET = 'P',  /* both ways: what goes over USB, unchanged */
};

typedef struct {
    uint8_t type, controller;
    uint16_t length;
} MessageHeader;

typedef struct {
    uint16_t vendor, product, release;
    uint8_t subclass, protocol;
} ControllerDescription;

static inline bool transfer_all(int file, void *data, size_t length, bool sending) {
    for (char *at = data; length;) {
        ssize_t done = sending ? write(file, at, length) : read(file, at, length);
        if (done < 0 && errno == EINTR) continue;
        if (done <= 0) return false;
        at += done;
        length -= (size_t)done;
    }
    return true;
}

/* One write, so that a message is never mixed with another one. */
static inline bool send_message(int file, uint8_t type, uint8_t controller, const void *data, uint16_t length) {
    uint8_t message[sizeof(MessageHeader) + MAX_PACKET];
    MessageHeader header = { type, controller, length };
    if (length > MAX_PACKET) return false;
    __builtin_memcpy(message, &header, sizeof header);
    if (length) __builtin_memcpy(message + sizeof header, data, length);
    return transfer_all(file, message, sizeof header + length, true);
}

/* ``data`` has room for MAX_PACKET bytes. */
static inline bool receive_message(int file, MessageHeader *header, void *data) {
    return transfer_all(file, header, sizeof *header, false) && header->length <= MAX_PACKET && transfer_all(file, data, header->length, false);
}

#endif
