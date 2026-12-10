#!/usr/bin/env python3
"""
Arctian-core Packer
1) Packs boot stages (stage1, stage2, main_kernel) and kernel_plus module
   into a bootable raw HDD disk image (build/arctian-core.img).
2) Generates an El Torito bootable ISO (build/arctian-core.iso).

HDD layout:
  LBA 0..          : stage1 + stage2 + main_kernel (boot image)
  LBA 2048         : superblock (SB_MAGIC=0x54435241)
  LBA 2049         : module table
  LBA 2050         : state sector
  LBA 4096..       : module images (512B AMOD header + binary)

ISO layout:
  boot_iso.img     : stage1_iso + stage2 + main_kernel
  kplus.bin        : kernel_plus module (AMOD header + binary, ISO9660 8.3 name)
"""
import os
import shutil
import struct
import subprocess
import sys

AMOD_MAGIC = 0x444F4D41
AMOD_ABI = 2
AMOD_FLAG_LZ4 = 1 << 8
SB_MAGIC = 0x54435241
SB_VERSION = 1
SECTOR = 512

SUPERBLOCK_LBA = 2048
MODULE_TABLE_LBA = 2049
STATE_LBA = 2050
MODULE_DATA_START_LBA = 4096
SLOTB_TABLE_LBA = 32768
MIN_SECTORS = 524288  # 256 MiB (accommodates AFS starting at LBA 65536)


def _lz4_emit_len(out: bytearray, n: int):
    while n >= 255:
        out.append(255)
        n -= 255
    out.append(n)


def lz4_compress_block(data: bytes) -> bytes:
    """Raw LZ4 block compressor (uses lz4 package if installed, else pure Python)."""
    try:
        import lz4.block  # type: ignore
        return lz4.block.compress(data, store_size=False)
    except ImportError:
        pass
    n = len(data)
    out = bytearray()
    if n < 13:
        out.append((n if n < 15 else 15) << 4)
        if n >= 15:
            _lz4_emit_len(out, n - 15)
        out.extend(data)
        return bytes(out)
    ht = [-1] * 65536
    ip = 0
    anchor = 0
    limit = n - 12
    ml_limit = n - 5
    mv = memoryview(data)
    while ip <= limit:
        v = int.from_bytes(mv[ip:ip + 4], "little")
        h = ((v * 2654435761) >> 16) & 0xFFFF
        ref = ht[h]
        ht[h] = ip
        if ref >= 0 and (ip - ref) <= 65535 and mv[ref:ref + 4] == mv[ip:ip + 4]:
            ml = 4
            while ip + ml < ml_limit and data[ref + ml] == data[ip + ml]:
                ml += 1
            lit_len = ip - anchor
            tok_lit = lit_len if lit_len < 15 else 15
            tok_ml = (ml - 4) if (ml - 4) < 15 else 15
            out.append((tok_lit << 4) | tok_ml)
            if lit_len >= 15:
                _lz4_emit_len(out, lit_len - 15)
            out.extend(mv[anchor:ip])
            off = ip - ref
            out.append(off & 0xFF)
            out.append((off >> 8) & 0xFF)
            if (ml - 4) >= 15:
                _lz4_emit_len(out, (ml - 4) - 15)
            ip += ml
            anchor = ip
        else:
            ip += 1
    lit_len = n - anchor
    out.append((lit_len if lit_len < 15 else 15) << 4)
    if lit_len >= 15:
        _lz4_emit_len(out, lit_len - 15)
    out.extend(mv[anchor:n])
    return bytes(out)


def cksum(data: bytes) -> int:
    s = 0x12345678
    for b in data:
        s = ((s << 1) & 0xFFFFFFFF) ^ (s >> 31) ^ b
        s &= 0xFFFFFFFF
    return s


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def pad(data: bytes, align: int = SECTOR) -> bytes:
    r = len(data) % align
    return data + b"\x00" * (align - r) if r else data


def elf_bss_size(path: str) -> int:
    data = read_bytes(path)
    if data[:4] != b"\x7fELF":
        return 0
    e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
    e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
    e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    total = 0
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sh_type = struct.unpack_from("<I", data, off + 4)[0]
        sh_size = struct.unpack_from("<Q", data, off + 0x20)[0]
        if sh_type == 8:
            total += sh_size
    return total


def build_amod(name, mtype, load_addr, image, bss_size, flags=0, checksum=None):
    if checksum is None:
        checksum = cksum(image)
    hdr = struct.pack(
        "<IHHIIIII32s16sI",
        AMOD_MAGIC, AMOD_ABI, mtype, load_addr, len(image), bss_size, 0,
        checksum,
        name.encode()[:31].ljust(32, b"\x00"),
        b"0.1".ljust(16, b"\x00"),
        flags,
    )
    return hdr + b"\x00" * (SECTOR - len(hdr)) + image


def build_efi_esp_img(bootx64_path: str, kernel_elf_path: str, out_img: str,
                      extra_files=None) -> int:
    for tool in ("mformat", "mmd", "mcopy"):
        if not shutil.which(tool):
            return 0

    extra_files = extra_files or []
    need_bytes = os.path.getsize(bootx64_path) + os.path.getsize(kernel_elf_path) + 2 * 1024 * 1024
    for src_path, _ in extra_files:
        need_bytes += os.path.getsize(src_path)
    mb = max(36, (need_bytes + (1024 * 1024 - 1)) // (1024 * 1024))
    img_bytes = mb * 1024 * 1024

    with open(out_img, "wb") as f:
        f.truncate(img_bytes)

    def _run(args):
        r = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode != 0:
            raise SystemExit(
                f"  ERROR: {' '.join(args)} failed (RC={r.returncode}): "
                + (r.stderr or b"").decode(errors="replace").strip()
            )

    _run(["mformat", "-i", out_img, "-F", "-v", "ARCTIAN_CORE", "::"])
    _run(["mmd", "-i", out_img, "::/EFI", "::/EFI/BOOT", "::/EFI/ARCTIAN"])
    _run(["mcopy", "-o", "-i", out_img, bootx64_path, "::/EFI/BOOT/BOOTX64.EFI"])
    _run(["mcopy", "-o", "-i", out_img, bootx64_path, "::/EFI/ARCTIAN/BOOTX64.EFI"])
    _run(["mcopy", "-o", "-i", out_img, kernel_elf_path, "::/EFI/ARCTIAN/KERNEL.ELF"])
    for src_path, fat_dst in extra_files:
        _run(["mcopy", "-o", "-i", out_img, src_path, fat_dst])
    live_flag = out_img + ".livecd"
    with open(live_flag, "wb") as lf:
        lf.write(b"LIVE")
    _run(["mcopy", "-o", "-i", out_img, live_flag, "::/EFI/ARCTIAN/LIVECD"])
    try:
        os.remove(live_flag)
    except OSError:
        pass
    return img_bytes


def _find_optional_file(env_name: str, candidates) -> str:
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return env_val if os.path.isfile(env_val) else ""
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return ""


def build_iso(objdir: str, stage2: bytearray, main_kernel: bytes,
              module_payloads, hd_boot: bytes, out_iso: str):
    if not shutil.which("xorriso"):
        raise SystemExit("  ERROR: 'xorriso' is required to build ISO")

    stage1_iso = bytearray(read_bytes(f"{objdir}/boot/stage1_iso.bin"))
    payload = bytes(stage2) + main_kernel
    if len(payload) > 0x40000:
        raise SystemExit(f"  ERROR: ISO boot payload exceeds 262144 bytes ({len(payload)})")
    mag = stage1_iso.find(b"PBYT")
    if mag < 4:
        print("  WARN: stage1_iso 'PBYT' marker not found")
    else:
        struct.pack_into("<I", stage1_iso, mag - 4, len(payload) & 0xFFFFFFFF)

    boot_iso = pad(bytes(stage1_iso) + payload, 2048)
    boot_sectors = len(boot_iso) // SECTOR

    os.makedirs(os.path.dirname(os.path.abspath(out_iso)), exist_ok=True)
    iso_root = os.path.join(
        os.path.dirname(os.path.abspath(out_iso)), f".iso_root_{os.getpid()}"
    )
    shutil.rmtree(iso_root, ignore_errors=True)
    os.makedirs(iso_root, exist_ok=True)

    with open(os.path.join(iso_root, "boot_iso.img"), "wb") as f:
        f.write(boot_iso)
    with open(os.path.join(iso_root, "hdimg.bin"), "wb") as f:
        f.write(hd_boot)
    for fname, disk in module_payloads:
        with open(os.path.join(iso_root, fname), "wb") as f:
            f.write(disk)

    bootx64_src = _find_optional_file("ARCTIAN_UEFI_EFI", ["build/uefi/BOOTX64.EFI"])
    kelf_src = _find_optional_file(
        "ARCTIAN_UEFI_KERNEL_ELF", [f"{objdir}/main_kernel/main_kernel.elf"]
    )
    has_uefi = False
    efi_bytes = 0
    if bootx64_src and kelf_src:
        efi_img_path = os.path.join(iso_root, "efi.img")
        esp_mods = []
        for fname, _ in module_payloads:
            src_p = os.path.join(iso_root, fname)
            if os.path.isfile(src_p):
                esp_mods.append((src_p, f"::/{fname.upper()}"))
        efi_bytes = build_efi_esp_img(bootx64_src, kelf_src, efi_img_path, esp_mods)
        if efi_bytes > 0:
            has_uefi = True
            os.makedirs(os.path.join(iso_root, "EFI", "BOOT"), exist_ok=True)
            os.makedirs(os.path.join(iso_root, "EFI", "ARCTIAN"), exist_ok=True)
            shutil.copyfile(bootx64_src, os.path.join(iso_root, "EFI", "BOOT", "BOOTX64.EFI"))
            shutil.copyfile(bootx64_src, os.path.join(iso_root, "EFI", "ARCTIAN", "BOOTX64.EFI"))
            shutil.copyfile(kelf_src, os.path.join(iso_root, "EFI", "ARCTIAN", "KERNEL.ELF"))
            with open(os.path.join(iso_root, "EFI", "ARCTIAN", "LIVECD"), "wb") as lf:
                lf.write(b"LIVE")

    tmp_iso = out_iso + ".part"
    if has_uefi:
        cmd = [
            "xorriso", "-as", "mkisofs", "-R", "-r", "-J", "-iso-level", "3",
            "-V", "ARCTIAN_CORE",
            "-part_like_isohybrid",
            "-b", "boot_iso.img", "-no-emul-boot",
            "-boot-load-size", str(boot_sectors),
            "-eltorito-alt-boot",
            "-e", "efi.img", "-no-emul-boot",
            "-isohybrid-gpt-basdat",
            "-o", tmp_iso, iso_root,
        ]
    else:
        cmd = [
            "xorriso", "-as", "mkisofs", "-R", "-r", "-J", "-iso-level", "3",
            "-V", "ARCTIAN_CORE",
            "-b", "boot_iso.img", "-no-emul-boot",
            "-boot-load-size", str(boot_sectors),
            "-o", tmp_iso, iso_root,
        ]

    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise SystemExit(
            f"  ERROR: ISO build failed (xorriso RC={r.returncode}): "
            + (r.stderr or b"").decode(errors="replace").strip()
        )
    if not os.path.exists(tmp_iso) or os.path.getsize(tmp_iso) < 1024:
        raise SystemExit("  ERROR: ISO output missing or empty: " + tmp_iso)
    os.replace(tmp_iso, out_iso)
    shutil.rmtree(iso_root, ignore_errors=True)
    mode_str = f"Hybrid BIOS+UEFI (ESP {efi_bytes // (1024 * 1024)} MB)" if has_uefi else "BIOS El Torito"
    print(f"  ISO     : {out_iso} ({os.path.getsize(out_iso)} bytes, boot {boot_sectors} sectors, {mode_str})")


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(root)

    objdir = os.environ.get("ARCTIAN_OBJ", "build/obj").replace("\\", "/")
    out_img = os.environ.get("ARCTIAN_OUT_IMG", "build/arctian-core.img")
    out_iso = os.environ.get("ARCTIAN_OUT_ISO", "build/arctian-core.iso")

    stage1 = read_bytes(f"{objdir}/boot/stage1.bin")
    stage2 = bytearray(read_bytes(f"{objdir}/boot/stage2.bin"))
    main_kernel = read_bytes(f"{objdir}/main_kernel/main_kernel.bin")

    if len(stage1) != 512:
        print(f"  WARN: stage1 is {len(stage1)} bytes (expected 512)")

    # Last 8 bytes of stage2 = main_kernel length (shared by HDD & ISO)
    struct.pack_into("<Q", stage2, len(stage2) - 8, len(main_kernel))

    boot_image = pad(stage1 + bytes(stage2) + main_kernel)
    boot_sectors = len(boot_image) // SECTOR
    if boot_sectors > SUPERBLOCK_LBA:
        raise SystemExit(f"  ERROR: boot image ({boot_sectors} sectors) overlaps SB LBA {SUPERBLOCK_LBA}")

    modules = [
        {
            "name": "kernel_plus",
            "iso_name": "kplus.bin",
            "type": 3,
            "bin": f"{objdir}/kernel_plus/kernel_plus.bin",
            "elf": f"{objdir}/kernel_plus/kernel_plus.elf",
            "load_addr": 0x00300000,
            "flags": 1,
        }
    ]

    next_lba = MODULE_DATA_START_LBA
    module_images = []
    module_entries = []
    module_payloads = []
    use_lz4 = os.environ.get("ARCTIAN_LZ4") == "1"

    for m in modules:
        image = read_bytes(m["bin"])
        bss = elf_bss_size(m["elf"])
        load_addr = m["load_addr"]
        flags = m["flags"]
        raw_cksum = cksum(image)
        payload = image
        if use_lz4:
            comp = struct.pack("<I", len(image)) + lz4_compress_block(image)
            if len(comp) < len(image):
                payload = comp
                flags |= AMOD_FLAG_LZ4
                print(f"  LZ4     : {m['name']:<12} {len(image)} -> {len(payload)} bytes")
        disk = pad(build_amod(m["name"], m["type"], load_addr, payload, bss, flags, raw_cksum))
        sectors = len(disk) // SECTOR
        module_images.append((next_lba, disk))
        module_payloads.append((m["iso_name"], disk))
        module_entries.append(
            struct.pack(
                "<32sHHIIIIIII",
                m["name"].encode()[:31].ljust(32, b"\x00"),
                m["type"], AMOD_ABI, flags, load_addr, next_lba, sectors,
                len(payload), 0, raw_cksum,
            )
        )
        next_lba += sectors

    module_table = b"".join(module_entries)
    module_table_sectors = max(1, (len(module_table) + SECTOR - 1) // SECTOR)
    module_table = pad(module_table)

    if next_lba > SLOTB_TABLE_LBA:
        raise SystemExit(f"  ERROR: module region end {next_lba} > slot-B table {SLOTB_TABLE_LBA}")

    total_sectors = max(next_lba + 64, MIN_SECTORS)
    total_bytes = total_sectors * SECTOR

    sb = struct.pack(
        "<IHHIIIIIII",
        SB_MAGIC, SB_VERSION, struct.calcsize("<IHHIIIIIII"),
        0, len(module_entries), MODULE_TABLE_LBA, module_table_sectors,
        STATE_LBA, 0, 0,
    )
    sb = sb[:-4] + struct.pack("<I", cksum(sb[:-4]))

    os.makedirs(os.path.dirname(os.path.abspath(out_img)), exist_ok=True)
    tmp_img = out_img + ".part"
    with open(tmp_img, "wb") as f:
        f.truncate(total_bytes)
        f.seek(0)
        f.write(boot_image)
        f.seek(SUPERBLOCK_LBA * SECTOR)
        f.write(sb)
        f.seek(MODULE_TABLE_LBA * SECTOR)
        f.write(module_table)
        for lba, disk in module_images:
            f.seek(lba * SECTOR)
            f.write(disk)
        f.flush()
        os.fsync(f.fileno())
    if os.path.getsize(tmp_img) != total_bytes:
        raise SystemExit("  ERROR: image write incomplete: " + tmp_img)
    os.replace(tmp_img, out_img)

    print("  Arctian-core packed")
    print(f"  Boot    : {boot_sectors} sectors ({len(boot_image)} bytes)")
    print(f"  SB      : LBA {SUPERBLOCK_LBA} ({len(module_entries)} module)")
    for m in module_entries:
        name = struct.unpack_from("<32s", m, 0)[0].split(b"\x00")[0].decode()
        lba = struct.unpack_from("<I", m, 44)[0]
        sec = struct.unpack_from("<I", m, 48)[0]
        print(f"  Module  : {name:<12} LBA {lba} ({sec} sectors)")
    print(f"  Image   : {out_img} ({total_sectors} sectors, {total_bytes // 1024} KB)")

    if not os.environ.get("ARCTIAN_SKIP_ISO"):
        build_iso(objdir, stage2, main_kernel, module_payloads, boot_image, out_iso)


if __name__ == "__main__":
    main()
