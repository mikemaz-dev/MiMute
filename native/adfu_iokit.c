/*
 * Native macOS IOKit USB transport for Actions Semiconductor ADFU (10d6:10d6).
 * Talks directly to the vendor bulk endpoints without requiring sudo or libusb.
 *
 * MIT License — Copyright (c) 2026 mikemaz-dev
 */
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    IOUSBInterfaceInterface300 **usb;
    UInt8 in_pipe;
    UInt8 out_pipe;
    UInt8 ep_in;
    UInt8 ep_out;
    UInt16 max_pkt;
} AdfuHandle;

static int same_prop(io_service_t s, CFStringRef key, int target) {
    CFTypeRef p = IORegistryEntryCreateCFProperty(s, key, kCFAllocatorDefault, 0);
    int v = -1;
    if (p && CFGetTypeID(p) == CFNumberGetTypeID()) {
        CFNumberGetValue(p, kCFNumberIntType, &v);
    }
    if (p) {
        CFRelease(p);
    }
    return v == target;
}

int adfu_probe_present(int vid, int pid) {
    io_iterator_t iter = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault,
                                     IOServiceMatching("IOUSBHostDevice"),
                                     &iter) != KERN_SUCCESS) {
        return 0;
    }
    int found = 0;
    io_service_t s = 0;
    while ((s = IOIteratorNext(iter))) {
        if (same_prop(s, CFSTR("idVendor"), vid) && same_prop(s, CFSTR("idProduct"), pid)) {
            found = 1;
            IOObjectRelease(s);
            break;
        }
        IOObjectRelease(s);
    }
    IOObjectRelease(iter);
    return found;
}

AdfuHandle *adfu_open(int vid, int pid) {
    io_iterator_t iter = 0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault,
                                     IOServiceMatching("IOUSBHostInterface"),
                                     &iter) != KERN_SUCCESS) {
        return NULL;
    }

    io_service_t s = 0;
    while ((s = IOIteratorNext(iter))) {
        if (same_prop(s, CFSTR("idVendor"), vid) &&
            same_prop(s, CFSTR("idProduct"), pid) &&
            same_prop(s, CFSTR("bInterfaceNumber"), 0) &&
            same_prop(s, CFSTR("bInterfaceClass"), 255) &&
            same_prop(s, CFSTR("bNumEndpoints"), 2)) {
            break;
        }
        IOObjectRelease(s);
    }
    IOObjectRelease(iter);
    if (!s) {
        return NULL;
    }

    IOCFPlugInInterface **plugin = NULL;
    SInt32 score = 0;
    if (IOCreatePlugInInterfaceForService(s, kIOUSBInterfaceUserClientTypeID,
                                          kIOCFPlugInInterfaceID, &plugin,
                                          &score) != KERN_SUCCESS) {
        IOObjectRelease(s);
        return NULL;
    }
    IOObjectRelease(s);

    IOUSBInterfaceInterface300 **usb = NULL;
    if ((*plugin)->QueryInterface(plugin,
                                  CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300),
                                  (LPVOID *)&usb) != 0) {
        (*plugin)->Release(plugin);
        return NULL;
    }
    (*plugin)->Release(plugin);

    IOReturn rc = (*usb)->USBInterfaceOpen(usb);
    if (rc != kIOReturnSuccess) {
        (*usb)->Release(usb);
        return NULL;
    }

    UInt8 in_p = 0, out_p = 0, ep_in = 0, ep_out = 0;
    UInt16 max_pkt = 0;
    for (UInt8 p = 1; p <= 2; p++) {
        UInt8 dir = 0, num = 0, kind = 0, interval = 0;
        UInt16 size = 0;
        if ((*usb)->GetPipeProperties(usb, p, &dir, &num, &kind, &size, &interval) != kIOReturnSuccess) {
            (*usb)->USBInterfaceClose(usb);
            (*usb)->Release(usb);
            return NULL;
        }
        if (kind != kUSBBulk) {
            continue;
        }
        if (dir == kUSBIn) {
            in_p = p;
            ep_in = (UInt8)(num | 0x80);
            max_pkt = size;
        } else if (dir == kUSBOut) {
            out_p = p;
            ep_out = num;
        }
    }
    if (!in_p || !out_p) {
        (*usb)->USBInterfaceClose(usb);
        (*usb)->Release(usb);
        return NULL;
    }

    AdfuHandle *h = (AdfuHandle *)calloc(1, sizeof(AdfuHandle));
    if (!h) {
        (*usb)->USBInterfaceClose(usb);
        (*usb)->Release(usb);
        return NULL;
    }
    h->usb = usb;
    h->in_pipe = in_p;
    h->out_pipe = out_p;
    h->ep_in = ep_in;
    h->ep_out = ep_out;
    h->max_pkt = max_pkt;
    return h;
}

void adfu_close(AdfuHandle *h) {
    if (!h) {
        return;
    }
    if (h->usb) {
        (*h->usb)->USBInterfaceClose(h->usb);
        (*h->usb)->Release(h->usb);
    }
    free(h);
}

int adfu_write(AdfuHandle *h, const uint8_t *buf, uint32_t len, uint32_t timeout_ms) {
    if (!h || !h->usb) {
        return -1;
    }
    UInt32 comp_to = timeout_ms + (timeout_ms < 500 ? 150 : 2000);
    IOReturn rc = (*h->usb)->WritePipeTO(h->usb, h->out_pipe, (void *)buf, len,
                                         timeout_ms, comp_to);
    return (rc == kIOReturnSuccess) ? (int)len : -(int)(rc & 0x7fffffff);
}

int adfu_read(AdfuHandle *h, uint8_t *buf, uint32_t max_len, uint32_t timeout_ms) {
    if (!h || !h->usb) {
        return -1;
    }
    UInt32 n = max_len;
    UInt32 comp_to = timeout_ms + (timeout_ms < 500 ? 150 : 2000);
    IOReturn rc = (*h->usb)->ReadPipeTO(h->usb, h->in_pipe, buf, &n,
                                        timeout_ms, comp_to);
    return (rc == kIOReturnSuccess) ? (int)n : -(int)(rc & 0x7fffffff);
}

int adfu_clear_stall(AdfuHandle *h) {
    if (!h || !h->usb) {
        return -1;
    }
    (*h->usb)->ClearPipeStallBothEnds(h->usb, h->in_pipe);
    (*h->usb)->ClearPipeStallBothEnds(h->usb, h->out_pipe);
    return 0;
}
