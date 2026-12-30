"""Cross-platform Actions ADFU/ADFUS USB transport.

- macOS: uses native IOKit via native/libadfu_iokit.dylib (zero sudo, zero libusb).
- Windows / Linux: uses pyusb + libusb (WinUSB driver via Zadig on Windows).
"""
import ctypes
import struct
import sys
import time
from typing import Callable, Optional

from core.paths import native_iokit_dylib
from core.sdk_bootstrap import loader_path

VID_ACTIONS = 0x10D6
PID_ADFU = 0x10D6
PID_STORAGE = 0x1101

ADFUS_ADDR = 0xBFC28000
LOADER_ADDR = 0xBFC2C000
FWSC_INIT = LOADER_ADDR + 0x200
READ_STUB = 0xBFC34000
XIP_STUB = 0xBFC34800
READ_BUF = 0xBFC35000
XIP_VIRT = 0x02000000
USB_CHUNK = 4096

MD25D80_JEDEC = bytes.fromhex("514014")
MD25D80_CTL_DUAL_SPI = 0x08171838
MD25D80_SPICLK = 0x000000C0

# MIPS32 encoders
ZERO, T0, T1, T2, T3, T4, RA = 0, 8, 9, 10, 11, 12, 31
NOP = 0


def _itype(op, rs, rt, imm): return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def _rtype(rd, rs, rt, fn): return (rs << 21) | (rt << 16) | (rd << 11) | fn
def lui(rt, imm): return _itype(0x0F, 0, rt, imm)
def ori(rt, rs, imm): return _itype(0x0D, rs, rt, imm)
def andi(rt, rs, imm): return _itype(0x0C, rs, rt, imm)
def addiu(rt, rs, imm): return _itype(0x09, rs, rt, imm)
def lw(rt, off, rs): return _itype(0x23, rs, rt, off)
def sw(rt, off, rs): return _itype(0x2B, rs, rt, off)
def beq(rs, rt, off): return _itype(0x04, rs, rt, off)
def bne(rs, rt, off): return _itype(0x05, rs, rt, off)
def jr(rs): return (rs << 21) | 0x08
def r_and(rd, rs, rt): return _rtype(rd, rs, rt, 0x24)
def r_or(rd, rs, rt): return _rtype(rd, rs, rt, 0x25)
def li32(rt, val): return [lui(rt, (val >> 16) & 0xFFFF), ori(rt, rt, val & 0xFFFF)]


def ck2(b: bytes) -> int:
    return sum(struct.unpack(f"<{len(b) // 2}H", b)) & 0xFFFF


def ck4(b: bytes) -> int:
    return sum(struct.unpack(f"<{len(b) // 4}I", b)) & 0xFFFFFFFF


_iokit_lib = None


def _get_iokit_lib():
    global _iokit_lib
    if _iokit_lib is not None:
        return _iokit_lib
    p = native_iokit_dylib()
    if sys.platform != "darwin" or not p.is_file():
        return None
    lib = ctypes.CDLL(str(p))
    lib.adfu_probe_present.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.adfu_probe_present.restype = ctypes.c_int
    lib.adfu_open.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.adfu_open.restype = ctypes.c_void_p
    lib.adfu_close.argtypes = [ctypes.c_void_p]
    lib.adfu_write.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32]
    lib.adfu_write.restype = ctypes.c_int
    lib.adfu_read.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32]
    lib.adfu_read.restype = ctypes.c_int
    lib.adfu_clear_stall.argtypes = [ctypes.c_void_p]
    lib.adfu_clear_stall.restype = ctypes.c_int
    _iokit_lib = lib
    return lib


def _pyusb_backend():
    try:
        import libusb_package  # type: ignore
        return libusb_package.get_libusb1_backend()
    except Exception:
        return None


def probe_usb_state() -> str:
    """Fast non-blocking check of current speaker USB state: 'adfu', 'storage', or 'disconnected'."""
    lib = _get_iokit_lib()
    if lib is not None:
        if lib.adfu_probe_present(VID_ACTIONS, PID_ADFU):
            return "adfu"
        if lib.adfu_probe_present(VID_ACTIONS, PID_STORAGE):
            return "storage"
        return "disconnected"

    # Cross-platform pyusb fallback (Windows / Linux)
    try:
        import usb.core  # type: ignore
        be = _pyusb_backend()
        if usb.core.find(idVendor=VID_ACTIONS, idProduct=PID_ADFU, backend=be) is not None:
            return "adfu"
        if usb.core.find(idVendor=VID_ACTIONS, idProduct=PID_STORAGE, backend=be) is not None:
            return "storage"
    except Exception:
        pass
    return "disconnected"


def active_backend_name() -> str:
    if _get_iokit_lib() is not None:
        return "macOS Native IOKit"
    return "libusb / WinUSB (pyusb)"


_IOKIT_ERRORS = {
    0xE0004051: "USB transaction timeout",
    0xE000404F: "USB pipe stalled",
    0xE00002ED: "USB device not responding / disconnected",
    0xE00002EB: "USB transfer aborted",
    0xE00002D8: "USB device not ready",
}


def _describe_iokit_rc(rc: int) -> str:
    if rc >= 0:
        return f"short transfer ({rc})"
    raw = (-rc) | 0x80000000
    name = _IOKIT_ERRORS.get(raw)
    return f"{name} (0x{raw:08x})" if name else f"IOKit 0x{raw:08x} (rc={rc})"


class _IOKitBackend:
    def __init__(self, lib, vid, pid):
        self._lib = lib
        self._h = lib.adfu_open(vid, pid)
        if not self._h:
            raise RuntimeError(f"Actions ADFU device ({vid:04x}:{pid:04x}) not found.")

    def write(self, data: bytes, timeout_ms: int = 5000):
        rc = self._lib.adfu_write(self._h, data, len(data), timeout_ms)
        if rc != len(data):
            raise IOError(f"USB write failed: {_describe_iokit_rc(rc)} (expected={len(data)} B)")

    def read(self, n: int, timeout_ms: int = 5000) -> bytes:
        buf = ctypes.create_string_buffer(n)
        rc = self._lib.adfu_read(self._h, buf, n, timeout_ms)
        if rc < 0:
            raise IOError(f"USB read failed: {_describe_iokit_rc(rc)}")
        return buf.raw[:rc]

    def clear_stall(self):
        if self._h:
            self._lib.adfu_clear_stall(self._h)

    def close(self):
        if self._h:
            self._lib.adfu_close(self._h)
            self._h = None


class _PyUsbBackend:
    """Cross-platform libusb/WinUSB backend for Windows & Linux."""

    def __init__(self, vid, pid):
        import usb.core  # type: ignore
        import usb.util  # type: ignore

        self._usb_util = usb.util
        dev = usb.core.find(idVendor=vid, idProduct=pid, backend=_pyusb_backend())
        if dev is None:
            raise RuntimeError(f"Actions ADFU device ({vid:04x}:{pid:04x}) not found.")
        self._dev = dev
        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except Exception:
            pass
        try:
            dev.set_configuration()
        except Exception:
            pass
        cfg = dev.get_active_configuration()
        intf = cfg[(0, 0)]
        usb.util.claim_interface(dev, intf.bInterfaceNumber)
        self._intf_num = intf.bInterfaceNumber

        self._ep_in = None
        self._ep_out = None
        for ep in intf:
            if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                continue
            if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                self._ep_in = ep.bEndpointAddress
            else:
                self._ep_out = ep.bEndpointAddress
        if self._ep_in is None or self._ep_out is None:
            self.close()
            raise RuntimeError("Could not autodetect ADFU bulk endpoints.")

    def write(self, data: bytes, timeout_ms: int = 5000):
        written = self._dev.write(self._ep_out, data, timeout=timeout_ms)
        if written != len(data):
            raise IOError(f"USB write failed ({written}/{len(data)})")

    def read(self, n: int, timeout_ms: int = 5000) -> bytes:
        return bytes(self._dev.read(self._ep_in, n, timeout=timeout_ms))

    def clear_stall(self):
        pass

    def close(self):
        if getattr(self, "_dev", None) is not None:
            try:
                self._usb_util.release_interface(self._dev, self._intf_num)
            except Exception:
                pass
            try:
                self._usb_util.dispose_resources(self._dev)
            except Exception:
                pass
            self._dev = None


class AdfuClient:
    """High-level ADFU/ADFUS protocol client over either native IOKit or pyusb."""

    def __init__(self, vid: int = VID_ACTIONS, pid: int = PID_ADFU):
        lib = _get_iokit_lib()
        if lib is not None:
            self._io = _IOKitBackend(lib, vid, pid)
        else:
            self._io = _PyUsbBackend(vid, pid)
        self.tag = 1

    def switch_storage_to_adfu(self) -> bool:
        """Issue Actions 0xCC identify ('ACTIONSUSBD') + 0xCB reboot-to-ADFU on 10d6:1101."""
        ident = self.inquiry()
        if ident != b"ACTIONSUSBD":
            raise RuntimeError(f"Unexpected USB Storage identify reply: {ident!r}")
        self.tag += 1
        cb = bytearray(16)
        cb[0] = 0xCB
        pkt = struct.pack("<4sIIBBB", b"USBC", self.tag, 2, 0x80, 0, 16) + bytes(cb)
        self.write(pkt)
        try:
            self.read(2, timeout_ms=1500)
            self.csw(timeout_ms=1500)
        except Exception:
            pass  # Device may already have rebooted into ADFU immediately after accepting 0xCB
        return True

    @classmethod
    def try_switch_storage_to_adfu(cls, on_log: Optional[Callable[[str], None]] = None) -> bool:
        """If speaker is in USB Storage mode (10d6:1101), try switching it to ADFU (10d6:10d6)."""
        if probe_usb_state() != "storage":
            return False
        log = on_log or (lambda _: None)
        try:
            with cls(VID_ACTIONS, PID_STORAGE) as st_client:
                st_client.switch_storage_to_adfu()
            log("Sent 0xCB switch to USB Storage (10d6:1101) — rebooting into ADFU (10d6:10d6)…")
            return True
        except Exception as exc:
            log(f"USB Storage (10d6:1101) detected, auto-switch unavailable ({exc}).")
            return False

    @classmethod
    def open_with_wait(
        cls,
        wait_sec: float = 0.0,
        cancel_check: Optional[Callable[[], bool]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ):
        if wait_sec <= 0:
            return cls()
        deadline = time.monotonic() + wait_sec
        announced = False
        tried_storage_switch = False
        while True:
            if cancel_check and cancel_check():
                raise InterruptedError("Cancelled by user.")
            try:
                client = cls()
                time.sleep(0.4)
                return client
            except RuntimeError:
                if not tried_storage_switch and probe_usb_state() == "storage":
                    tried_storage_switch = True
                    if cls.try_switch_storage_to_adfu(on_log=on_log):
                        time.sleep(1.5)
                        continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out after {int(wait_sec)}s waiting for ADFU (10d6:10d6).")
                if not announced and on_log:
                    on_log(f"Waiting for speaker in ADFU mode (10d6:10d6) via {active_backend_name()}...")
                    announced = True
                time.sleep(0.25)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._io.close()

    def write(self, data: bytes, timeout_ms: int = 5000):
        self._io.write(data, timeout_ms)

    def read(self, n: int, timeout_ms: int = 5000) -> bytes:
        return self._io.read(n, timeout_ms)

    def clear_stall(self):
        self._io.clear_stall()

    def drain(self):
        for _ in range(8):
            try:
                if not self.read(512, timeout_ms=150):
                    break
            except Exception:
                break

    def cbw(self, sub: int, length: int, addr: int, dir_in: bool) -> bytes:
        self.tag += 1
        cb = bytearray(16)
        cb[0], cb[1] = 0xCD, sub
        struct.pack_into("<II", cb, 5, length, addr)
        flags = 0x80 if dir_in else 0x00
        return struct.pack("<4sIIBBB", b"USBC", self.tag, length, flags, 0, 16) + bytes(cb)

    def csw(self, timeout_ms: int = 5000):
        raw = self.read(13, timeout_ms=timeout_ms)
        if len(raw) != 13 or raw[:4] != b"USBS":
            raise IOError(f"Bad CSW: {raw.hex()}")
        if raw[12] != 0:
            raise IOError(f"CSW status error: {raw[12]}")

    def inquiry(self) -> bytes:
        self.tag += 1
        cb = bytearray(16)
        cb[0], cb[7] = 0xCC, 11
        pkt = struct.pack("<4sIIBBB", b"USBC", self.tag, 11, 0x80, 0, 16) + bytes(cb)
        self.write(pkt)
        data = self.read(11)
        self.csw()
        return data

    def write_ram(self, addr: int, blob: bytes):
        for off in range(0, len(blob), USB_CHUNK):
            part = blob[off:off + USB_CHUNK]
            self.write(self.cbw(0x13, len(part), addr + off, False))
            self.write(part)
            self.csw()

    def read_ram(self, addr: int, length: int) -> bytes:
        out = bytearray()
        for off in range(0, length, USB_CHUNK):
            n = min(USB_CHUNK, length - off)
            self.write(self.cbw(0x93, n, addr + off, True))
            got = self.read(n)
            if len(got) != n:
                raise IOError(f"Short RAM read at 0x{addr + off:08x}: {len(got)}/{n}")
            out += got
            self.csw()
        return bytes(out)

    def switch(self, addr: int):
        self.write(self.cbw(0x20, 0, addr, False))
        self.csw()

    def call(self, addr: int, timeout_ms: int = 30000):
        self.write(self.cbw(0x21, 0, addr, False))
        self.csw(timeout_ms=timeout_ms)

    def status(self, length: int) -> bytes:
        self.write(self.cbw(0xA3, length, 0, True))
        data = self.read(length)
        self.csw()
        return data


def start_adfus(adfu: AdfuClient, on_log: Optional[Callable[[str], None]] = None):
    log = on_log or (lambda _: None)
    loader = loader_path("ADFUS.BIN").read_bytes()

    # Ask Boot ROM 0xCC inquiry FIRST:
    # - If Boot ROM is active (even when stale ADFUS bytes remain in SRAM after a soft reboot
    #   or 10d6:1101 -> 10d6:10d6 switch), inquiry ALWAYS returns b"\x00CADFUD\x18QA\x00".
    # - If ADFUS is already running in RAM, it rejects 0xCC; we then drain and verify resident RAM.
    boot_rom_active = False
    try:
        inq = adfu.inquiry()
        log(f"Boot ROM inquiry: {inq!r}")
        if inq == b"\x00CADFUD\x18QA\x00":
            boot_rom_active = True
    except Exception as exc:
        log(f"0xCC inquiry declined ({exc!r}); checking if ADFUS is already running in RAM...")
        adfu.clear_stall()
        adfu.drain()

    if not boot_rom_active:
        try:
            cur = adfu.read_ram(ADFUS_ADDR, len(loader))
            if cur == loader:
                log("Reusing live resident ADFUS in RAM.")
                return
        except Exception:
            adfu.clear_stall()
            adfu.drain()
        raise RuntimeError(
            "Колонка осталась в прошлой USB-сессии ADFU. "
            "Отключите кабель USB-C, зажмите питание на 12 сек (для сброса) "
            "и снова войдите в ADFU («−» + кабель)."
        )

    adfu.write_ram(ADFUS_ADDR, loader)
    if adfu.read_ram(ADFUS_ADDR, len(loader)) != loader:
        raise RuntimeError("ADFUS RAM read-back mismatch.")
    adfu.switch(ADFUS_ADDR)
    verified = False
    last_info = ""
    for attempt in range(3):
        time.sleep(0.35)
        if attempt > 0:
            # Only clear/drain on retry - forcing a timeout drain on the happy path
            # can desync the bulk pipe on macOS Apple Silicon USB-C controllers.
            adfu.clear_stall()
            adfu.drain()
        try:
            got = adfu.read_ram(ADFUS_ADDR, len(loader))
            if got == loader:
                verified = True
                break
            diffs = [(i, b, a) for i, (a, b) in enumerate(zip(got, loader)) if a != b]
            sample = ", ".join(f"+0x{i:04x}: exp {exp:02x} got {rd:02x}" for i, exp, rd in diffs[:8])
            if len(diffs) > 8:
                sample += f" (+{len(diffs) - 8} more)"
            last_info = f"attempt {attempt + 1}: {len(diffs)}/{len(loader)} B differ [{sample}]"
            log(f"ADFUS post-SWITCH verify mismatch ({last_info}); retrying...")
        except Exception as exc:
            last_info = f"attempt {attempt + 1}: {exc!r}"
            log(f"ADFUS post-SWITCH read error ({last_info}); retrying...")
    if not verified:
        raise RuntimeError(f"ADFUS post-SWITCH verification failed ({last_info}).")
    log("ADFUS service agent running OK.")


def run_hwsc(adfu: AdfuClient) -> bytes:
    hwsc = loader_path("NorHwsc.bin").read_bytes()
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            adfu.write_ram(LOADER_ADDR, hwsc)
            if adfu.read_ram(LOADER_ADDR, len(hwsc)) != hwsc:
                raise RuntimeError("HWSC RAM read-back mismatch.")
            adfu.call(LOADER_ADDR)
            st = adfu.status(36)
            if st[16:20] != bytes(4):
                raise RuntimeError(f"HWSC returned unexpected status header: {st.hex(' ')}")
            return st[20:23]
        except IOError as exc:
            last_exc = exc
            if attempt == 0:
                adfu.clear_stall()
                time.sleep(0.2)
                continue
            raise IOError(
                f"{exc} (zero bytes written to flash - reconnect USB-C / re-enter ADFU and retry)"
            ) from exc
    assert last_exc is not None
    raise last_exc


def build_xip_init_stub(logical: int, crc_end: int, final_ctl: int = MD25D80_CTL_DUAL_SPI, spiclk: int = MD25D80_SPICLK) -> bytes:
    c = []

    def wr(addr, val):
        c.extend(li32(T0, addr)); c.extend(li32(T1, val)); c.append(sw(T1, 0, T0))

    def setb(addr, mask):
        c.extend(li32(T0, addr)); c.append(lw(T1, 0, T0))
        c.extend(li32(T2, mask)); c.append(r_or(T1, T1, T2)); c.append(sw(T1, 0, T0))

    def clrb(addr, mask):
        c.extend(li32(T0, addr)); c.append(lw(T1, 0, T0))
        c.extend(li32(T2, (~mask) & 0xFFFFFFFF)); c.append(r_and(T1, T1, T2)); c.append(sw(T1, 0, T0))

    def delay(n=8):
        c.append(addiu(T3, ZERO, n))
        top = len(c)
        c.append(addiu(T3, T3, -1))
        c.append(bne(T3, ZERO, top - (len(c) + 1))); c.append(NOP)

    def wait(addr, mask, want_set, limit=0x4000):
        c.extend(li32(T0, addr)); c.extend(li32(T4, limit))
        top = len(c)
        c.append(lw(T1, 0, T0)); c.append(andi(T1, T1, mask)); c.append(addiu(T4, T4, -1))
        c.append((bne if want_set else beq)(T1, ZERO, 2)); c.append(NOP)
        c.append(bne(T4, ZERO, top - (len(c) + 1))); c.append(NOP)

    ctl, sta, cache, inval = 0xC0110000, 0xC0110004, 0xC0140000, 0xC0140004
    wr(0xC0001064, 0x001FFFFF); delay()
    wr(0xC0001028, spiclk); delay()
    clrb(0xC0000000, 0x0040); delay(); setb(0xC0000000, 0x0040); delay()
    clrb(0xC0000000, 0x4000); delay(); setb(0xC0000000, 0x4000); delay()
    setb(ctl, 0x100)
    setb(0xC012001C, 1)
    wait(sta, 0x100, True)
    wr(ctl, 0x00180008); delay()
    wr(0xC0110020, crc_end)
    wr(0xC0140008, crc_end)
    wr(0xC014000C, 0x003FFFC0)
    setb(cache, 1)
    c.extend(li32(T0, cache)); c.append(lw(T1, 0, T0)); c.append(lw(T1, 0, T0))
    delay()
    clrb(cache, 4)
    wr(inval, 1); wait(inval, 1, False)
    clrb(ctl, 0x20); setb(ctl, 0x20); clrb(ctl, 0x10); setb(ctl, 0x10)
    clrb(ctl, 0x2000)
    setb(ctl, 0x1000); clrb(ctl, 0x8000)
    wr(ctl, final_ctl)
    wr(sta, 0x80)
    c.extend(li32(T0, 0xC00A0090)); c.extend(li32(T1, logical)); c.append(sw(T1, 4, T0))
    c.extend(li32(T1, 0x40000000 | XIP_VIRT)); c.append(sw(T1, 0, T0))
    clrb(ctl, 0x100); wait(sta, 0x100, False)
    wr(inval, 1); wait(inval, 1, False)
    c.append(jr(RA)); c.append(NOP)
    return struct.pack(f"<{len(c)}I", *c)


def build_xip_remap_stub(logical: int) -> bytes:
    c = []
    c.extend(li32(T0, 0xC0110004)); c.extend(li32(T1, 0x80)); c.append(sw(T1, 0, T0))
    c.extend(li32(T0, 0xC00A0090)); c.extend(li32(T1, logical)); c.append(sw(T1, 4, T0))
    c.extend(li32(T1, 0x40000000 | XIP_VIRT)); c.append(sw(T1, 0, T0))
    c.extend(li32(T0, 0xC0140004)); c.extend(li32(T1, 1)); c.append(sw(T1, 0, T0))
    c.extend(li32(T4, 0x4000))
    top = len(c)
    c.append(lw(T1, 0, T0)); c.append(andi(T1, T1, 1)); c.append(addiu(T4, T4, -1))
    c.append(beq(T1, ZERO, 2)); c.append(NOP)
    c.append(bne(T4, ZERO, top - (len(c) + 1))); c.append(NOP)
    c.append(jr(RA)); c.append(NOP)
    return struct.pack(f"<{len(c)}I", *c)


def read_xip_range(
    adfu: AdfuClient,
    total_len: int,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> bytes:
    buf = bytearray()
    win = 0x10000
    for off in range(0, total_len, win):
        n = min(win, total_len - off)
        rstub = build_xip_remap_stub(off)
        adfu.write_ram(XIP_STUB, rstub)
        adfu.call(XIP_STUB)
        buf += adfu.read_ram(XIP_VIRT, n)
        if on_progress:
            on_progress(len(buf), total_len)
    return bytes(buf)
