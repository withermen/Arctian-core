# Arctian-core

Standalone, UI-free **x86-64 & AArch64 (Raspberry Pi 4)** operating system kernel extracted from **Arctian OS** (`v1.5.0-core`).

Arctian-core contains only the bootloaders, core bootstrap & service kernels (`main_kernel`, `kernel_plus`), modular shared library (`lib/`), ARM64 BCM2711 HAL (`arch/aarch64/`), and embedded headless shells (`arctian-core>` on x86-64, `arctian-rpi4>` on Raspberry Pi 4), with **zero LVGL and zero GUI/desktop dependencies**.

## Architecture & Capabilities

### x86-64 (`boot/`, `main_kernel/`, `kernel_plus/`)
- **Bootloader (`boot/`)**: 16->32->64-bit BIOS MBR (`stage1.asm`, `stage2.asm`), El Torito ISO9660 (`stage1_iso.asm`), and UEFI x64 (`boot/uefi/`).
- **Bootstrap Kernel (`main_kernel/`)**: GDT/IDT/PIC/ISR, 4-level x86-64 VMM & paging, `SYSCALL`/`SYSRET` + Ring-3 isolation, ELF64 & `.wlf` userland loader, AMOD module loader.
- **Extended Kernel (`kernel_plus/`)**:
  - **SMP & Scheduling**: ACPI MADT/APIC discovery, AP trampoline (`apboot.c`), per-CPU state, preemptive scheduler, processes, threads, IPC, and capability guards (`caps.c`).
  - **Storage & Filesystems**: ATA PIO/DMA, AHCI (SATA), NVMe, ATAPI/ISO9660, FAT32, and **AFS v7** journaling filesystem with optional disk encryption.
  - **USB & HID**: UHCI, EHCI, and xHCI host controllers with USB HID, MSD, net, and Wi-Fi class drivers.
  - **Networking & Security**: VirtIO-Net, e1000, RTL8169, Intel `iwlwifi` AX201 (with embedded microcode), Realtek/Atheros Wi-Fi, ARP/IPv4/IPv6/DHCP/DNS/TCP/UDP/NTP/HTTP/HTTPS, stateful firewall, and **mbedTLS 3.6.2 (TLS 1.3)**.
  - **Audio & POSIX Layer**: 8-slot PCM audio mixer (AC97 / Intel HDA / VirtIO-Snd), POSIX ELF64 FD/socket/signal/process syscalls (`kernel_plus/posix/`).
  - **Headless Shell (`core_shell.c`)**: Interactive serial (`COM1`) and VGA text console `arctian-core>` shell (`help`, `uname`, `uptime`, `mem`, `ps`, `ls`, `cat`, `mkdir`, `rm`, `net`, `exec`, `reboot`, `halt`).

### AArch64 — Raspberry Pi 4 / BCM2711 (`arch/aarch64/`, `boot/rpi4/`)
- **Boot & Exception Levels**: `boot.S` EL3/EL2 -> EL1 transition, EL1 exception vectors, 1:1 identity MMU (`mmu.c`), heap allocator (`heap.c`), ARM Generic Timer (`timer.c`), GIC-400 interrupt controller (`gic.c`).
- **Console & Display**: PL011 UART0 (`uart.c`) and VideoCore Mailbox HDMI framebuffer console (`mbox.c`, `hdmi.c`) driving the `arctian-rpi4>` shell.
- **Networking & Peripherals**: BCM2711 GENET v5 Gigabit Ethernet (`genet_rpi4.c`), SDIO + BCM43455 Wi-Fi (`sdio_brcm_rpi4.c` + `boot/rpi4/firmware/brcm/`), PCIe RC + VL805 xHCI USB (`xhci_rpi4.c`), and hardware probe (`hw_probe.c`).
- **EL0 POSIX & ASI HAL**: EL0 user-mode ELF64 loader & `SVC #0` POSIX syscall layer with startup selftest (`el0_posix.c`), plus pure kernel ASI HAL (`asi_arm64.c`).

### Modular Library Layout (`lib/`)
UI-free shared components organized by subsystem:
- `lib/core/` — allocator, console, printf, klog, sbio, diag, `util.c`, `recover.asm`
- `lib/drivers/` — serial, ATAPI, MMIO, ATA/AHCI/NVMe block drivers, netdev, EC
- `lib/storage/` — blockdev, media loader, storage abstraction, diskcrypt header
- `lib/fs/` — AFS v7, FAT32, ISO9660, VFS layer
- `lib/crypto/` — `mbedtls_port.c`
- `lib/wolf/` — `wolf.c`

## Zero UI / Zero LVGL Dependencies

This repository excludes `desktop/`, `third_party/lvgl/`, `lib/gfx/`, `install/`, `store/`, `sdk/`, fonts, wallpapers, and logos. Both `x86_64` and `aarch64` targets build purely headless without any GUI or LVGL headers.

## Building & Running (WSL / Linux)

### Prerequisites
- **x86-64**: `gcc`, `ld`, `ar`, `objcopy`, `nasm`, `make`, `python3`, `xorriso` (and `mtools` for hybrid UEFI ESP in ISO), `qemu-system-x86_64`.
- **AArch64 (Raspberry Pi 4)**: `aarch64-linux-gnu-gcc`, `aarch64-linux-gnu-ld`, `aarch64-linux-gnu-objcopy`, `dosfstools` (`mkfs.vfat`), `mtools` (`mcopy`, `mmd`), `qemu-system-aarch64`.

### Build x86-64 disk image & ISO
```sh
make -j4 pack
```
Outputs:
- `build/arctian-core.img` — Bootable raw disk image (Superblock at LBA 2048, `kernel_plus` module at LBA 4096)
- `build/arctian-core.iso` — Bootable El Torito ISO (Hybrid BIOS+UEFI when `ld` supports `i386pep`)

### Build AArch64 (Raspberry Pi 4) kernel & bootable SD image
```sh
make -j4 rpi4      # builds build/rpi4/kernel8.elf and build/rpi4/kernel8.img
make -j4 rpi4-img  # builds 64 MB MBR + FAT32 SD image: build/arctian-1.5.0-core-rpi4.img
```

### Run headless in QEMU
```sh
# x86-64
make qemu
# or
qemu-system-x86_64 -drive file=build/arctian-core.img,format=raw -m 512M -smp 2 -nographic -no-reboot

# AArch64 (Raspberry Pi 4)
make qemu-rpi4
```

---

## Türkçe Özet

**Arctian-core**, Arctian OS'un masaüstü arayüzü (`desktop/`), LVGL, mağaza ve kullanıcı alanı SDK bileşenlerinden tamamen arındırılmış saf **x86-64 ve ARM64 (Raspberry Pi 4)** çekirdek deposudur:

- **Sıfır GUI / Sıfır LVGL bağımlılığı**: Yalnızca `boot/`, `main_kernel/`, `kernel_plus/`, `arch/aarch64/`, modüler `lib/{core,drivers,storage,fs,crypto,wolf}/`, `include/arctian/` ve `third_party/{mbedtls,firmware}` içerir.
- **x86-64 alt sistemleri**: SMP çok çekirdek desteği, VMM/sayfalama, `SYSCALL`/`SYSRET` Ring-3 izolasyonu, ELF64/`.wlf` yükleyici, AFS v7 günlüklemeli dosya sistemi, ATA/AHCI/NVMe disk sürücüleri, UHCI/EHCI/xHCI USB, VirtIO-Net/e1000/rtl8169/iwlwifi ağ sürücüleri, TCP/IP + mbedTLS TLS 1.3, 8 kanallı PCM ses karıştırıcı ve **`arctian-core>`** headless kabuğu.
- **ARM64 (Raspberry Pi 4 / BCM2711)**: EL3/EL2->EL1 önyükleme, ARMv8 1:1 MMU, GIC-400, Generic Timer, PL011 UART + HDMI konsol, GENET v5 Ethernet, BCM43455 SDIO Wi-Fi, VL805 xHCI USB, EL0 POSIX `SVC #0` ELF64 yükleyici ve **`arctian-rpi4>`** kabuğu.
- **Derleme**: `make -j4 pack` ile x86-64 imaj/ISO, `make -j4 rpi4-img` ile 64 MB FAT32 Raspberry Pi 4 SD kart imajı (`build/arctian-1.5.0-core-rpi4.img`) üretilir.

## License

See [LICENSE](LICENSE) (CC BY 4.0 for Arctian code; vendored components under `third_party/` retain their respective licenses: mbedTLS Apache-2.0, Intel iwlwifi binary firmware license; `boot/rpi4/firmware/` contains Raspberry Pi Foundation firmware blobs).
