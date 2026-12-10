# Arctian-core

Standalone, UI-free x86-64 operating system kernel extracted from **Arctian OS** (`v1.5.0-core`).

Arctian-core contains only the bootloader, core bootstrap kernel (`main_kernel`), modular driver/service kernel (`kernel_plus`), and embedded headless shell (`arctian-core>`), with **zero LVGL and zero GUI/desktop dependencies**.

## Architecture & Capabilities

- **Bootloader (`boot/`)**: 16->32->64-bit BIOS MBR (`stage1.asm`, `stage2.asm`), El Torito ISO9660 (`stage1_iso.asm`), and UEFI x64 (`boot/uefi/`).
- **Bootstrap Kernel (`main_kernel/`)**: GDT/IDT/PIC/ISR, 4-level x86-64 VMM & paging, `SYSCALL`/`SYSRET` + Ring-3 isolation, ELF64 & `.wlf` userland loader, AMOD module loader.
- **Extended Kernel (`kernel_plus/`)**:
  - **SMP & Scheduling**: ACPI MADT/APIC discovery, AP trampoline (`apboot.c`), per-CPU state, preemptive scheduler, processes, threads, IPC, and capability guards (`caps.c`).
  - **Storage & Filesystems**: ATA PIO/DMA, AHCI (SATA), NVMe, ATAPI/ISO9660, FAT32, and **AFS v7** journaling filesystem with optional disk encryption.
  - **Networking & Security**: VirtIO-Net, e1000, RTL8169, Intel `iwlwifi` AX201 (with embedded microcode), Realtek/Atheros Wi-Fi, ARP/IPv4/IPv6/DHCP/DNS/TCP/UDP/NTP/HTTP/HTTPS, stateful firewall, and **mbedTLS 3.6.2 (TLS 1.3)**.
  - **Audio & POSIX Layer**: 8-slot PCM audio mixer (AC97 / Intel HDA), POSIX FD/socket/signal/process syscalls.
  - **Headless Shell (`core_shell.c`)**: Interactive serial (`COM1`) and VGA text console `arctian-core>` shell (`help`, `uname`, `uptime`, `mem`, `ps`, `ls`, `cat`, `mkdir`, `rm`, `net`, `exec`, `reboot`, `halt`).

## Zero UI / Zero LVGL Dependencies

This repository excludes `desktop/`, `third_party/lvgl/`, `install/`, `store/`, `sdk/`, fonts, wallpapers, and logos. `kernel_plus` boots directly into the headless `arctian-core>` shell when no `desktop` module is present.

## Building & Running (WSL / Linux)

### Prerequisites
- `gcc` (x86_64 ELF toolchain), `ld`, `ar`, `objcopy`, `nasm`, `make`, `python3`, `xorriso` (and `mtools` for hybrid UEFI ESP in ISO), `qemu-system-x86_64`.

### Build disk image & ISO
```sh
make -j4 pack
```
Outputs:
- `build/arctian-core.img` — Bootable raw disk image (Superblock at LBA 2048, `kernel_plus` module at LBA 4096)
- `build/arctian-core.iso` — Bootable El Torito ISO (Hybrid BIOS+UEFI when `ld` supports `i386pep`)

### Run headless in QEMU
```sh
make qemu
```
Or directly:
```sh
qemu-system-x86_64 -drive file=build/arctian-core.img,format=raw -m 512M -smp 2 -nographic -no-reboot
```

---

## Türkçe Özet

**Arctian-core**, Arctian OS'un masaüstü arayüzü (`desktop/`), LVGL, mağaza ve kullanıcı alanı SDK bileşenlerinden tamamen arındırılmış saf **x86-64 çekirdek** deposudur:

- **Sıfır GUI / Sıfır LVGL bağımlılığı**: Yalnızca `boot/`, `main_kernel/`, `kernel_plus/`, çekirdek `lib/`, `include/arctian/` ve `third_party/mbedtls` + `firmware` içerir.
- **Tam çekirdek alt sistemleri**: SMP çok çekirdek desteği, VMM/sayfalama, `SYSCALL`/`SYSRET` Ring-3 izolasyonu, ELF64/`.wlf` yükleyici, AFS v7 günlüklemeli dosya sistemi, ATA/AHCI/NVMe disk sürücüleri, VirtIO-Net/e1000/rtl8169/iwlwifi ağ sürücüleri, TCP/IP + mbedTLS TLS 1.3, 8 kanallı PCM ses karıştırıcı ve seri port/konsol üzerinden çalışan **`arctian-core>`** headless kabuğu.
- **Derleme ve QEMU testi**: `make -j4 pack` komutuyla `build/arctian-core.img` ve `build/arctian-core.iso` üretilir; `make qemu` veya `qemu-system-x86_64 -drive file=build/arctian-core.img,format=raw -m 512M -nographic` ile başsız (headless) olarak başlatılır.

## License

See [LICENSE](LICENSE) (CC BY 4.0 for Arctian code; vendored components under `third_party/` retain their respective licenses: mbedTLS Apache-2.0, Intel iwlwifi binary firmware license).
