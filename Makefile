# Arctian-core - UI-free modular x86-64 kernel build

.DEFAULT_GOAL := all

NASM    ?= nasm
CC      ?= gcc
LD      ?= ld
AR      ?= ar
OBJCOPY ?= objcopy
QEMU    ?= qemu-system-x86_64
OUT_DIR ?= build

EXTRA_CFLAGS ?=

DEBUG ?= 0
ifeq ($(DEBUG),1)
override EXTRA_CFLAGS += -DARCTIAN_DEBUG_BOOT -DARCTIAN_AUTOUSER
endif
ifeq ($(NET_TEST),1)
override EXTRA_CFLAGS += -DARCTIAN_NET_SELFTEST
endif

SELFTEST ?= 0
ifeq ($(SELFTEST),1)
override EXTRA_CFLAGS += -DARCTIAN_KERNEL_SELFTESTS
endif

WFL_SELFTEST ?= 0
ifeq ($(WFL_SELFTEST),1)
override EXTRA_CFLAGS += -DARCTIAN_WLF_SELFTEST
endif

VERSION_STR := $(shell python3 -c "import json;print(json.load(open('version.json'))['version'])" 2>/dev/null)
ifeq ($(strip $(VERSION_STR)),)
VERSION_STR := 1.5.0-core
endif
VERSION_CFLAGS := -DARCTIAN_VERSION_STR='"$(VERSION_STR)"'

FLAGS_HASH := $(shell printf '%s' '$(EXTRA_CFLAGS) $(VERSION_CFLAGS)' | md5sum | cut -c1-8)
BUILD = $(OUT_DIR)/obj-$(FLAGS_HASH)
IMG_DIR = $(OUT_DIR)

COMMON = -std=gnu11 -m64 -ffreestanding -nostdlib -nostartfiles -nodefaultlibs \
         -Wall -Wextra -O2 -fno-pic -fno-asynchronous-unwind-tables \
         -mno-red-zone -fno-stack-protector -DNDEBUG -MMD -MP \
         $(VERSION_CFLAGS) $(EXTRA_CFLAGS)

CORE_INCLUDES = -Iinclude/arctian -Imain_kernel -Ikernel_plus/drivers -Ikernel_plus/net \
                -Ikernel_plus/tls -Ikernel_plus/posix -Ikernel_plus/system \
                -Ilib -Ithird_party -Ithird_party/mbedtls/include

-include $(shell find $(BUILD) -name '*.d' 2>/dev/null)

LIB_SRCS = lib/util.c lib/console.c lib/printf.c lib/alloc.c lib/storage.c \
           lib/serial.c lib/sbio.c lib/atapi.c lib/iso9660.c lib/media.c lib/fs.c lib/mmio.c \
           lib/blockdev.c lib/blk_ata.c lib/blk_ahci.c lib/blk_nvme.c lib/afs.c lib/fat32.c lib/klog.c \
           lib/netdev.c lib/diag.c lib/ec.c

MAIN_C   = $(filter-out main_kernel/wlf_user.c main_kernel/vmm_space.c,$(wildcard main_kernel/*.c)) $(LIB_SRCS)
MAIN_ASM = $(filter-out main_kernel/isr.asm,$(wildcard main_kernel/*.asm))
ISR_STUB_OBJ = $(BUILD)/main_kernel/isr_stubs.o
RECOVER_OBJ  = $(BUILD)/lib/recover.o

KP_C = kernel_plus/init.c main_kernel/idt.c main_kernel/isr.c main_kernel/paging.c \
       main_kernel/syscall.c main_kernel/pic.c \
       main_kernel/loader.c main_kernel/vmm_space.c main_kernel/wlf_user.c \
       $(LIB_SRCS) lib/mbedtls_port.c \
       $(wildcard kernel_plus/drivers/*.c) \
       $(wildcard kernel_plus/net/*.c) \
       $(wildcard kernel_plus/tls/*.c) \
       $(wildcard kernel_plus/system/*.c) \
       $(wildcard kernel_plus/posix/*.c)

KP_ASM = $(sort $(wildcard kernel_plus/system/*.S) $(wildcard kernel_plus/posix/*.S) kernel_plus/drivers/iwl_fw.S)

# --- mbedTLS (TLS 1.3, Apache-2.0) ---
MBEDTLS_DIR  = third_party/mbedtls
MBEDTLS_SRCS = $(wildcard $(MBEDTLS_DIR)/library/*.c)
MBEDTLS_OBJS = $(patsubst $(MBEDTLS_DIR)/library/%.c,$(BUILD)/mbedtls/%.o,$(MBEDTLS_SRCS))
MBEDTLS_LIB  = $(BUILD)/mbedtls/libmbedtls.a

MAIN_OBJS = $(patsubst %.c,$(BUILD)/%.o,$(MAIN_C)) $(patsubst %.asm,$(BUILD)/%.o,$(MAIN_ASM)) $(ISR_STUB_OBJ) $(RECOVER_OBJ)
KP_OBJS   = $(patsubst %.c,$(BUILD)/%.o,$(KP_C)) $(patsubst %.S,$(BUILD)/%.o,$(KP_ASM)) $(BUILD)/main_kernel/ring3_user.o $(ISR_STUB_OBJ) $(RECOVER_OBJ)

.PHONY: all boot main_kernel kernel_plus pack qemu qemu-iso efi clean

all: pack

boot:        $(BUILD)/boot/stage1.bin $(BUILD)/boot/stage1_iso.bin $(BUILD)/boot/stage2.bin
main_kernel: $(BUILD)/main_kernel/main_kernel.bin
kernel_plus: $(BUILD)/kernel_plus/kernel_plus.bin

HAS_PE_LD := $(findstring i386pep,$(shell $(LD) -V 2>/dev/null))
PACK_EFI  := $(if $(HAS_PE_LD),efi,)

pack: boot main_kernel kernel_plus $(PACK_EFI)
	ARCTIAN_OBJ=$(BUILD) ARCTIAN_OUT_IMG=$(OUT_DIR)/arctian-core.img ARCTIAN_OUT_ISO=$(OUT_DIR)/arctian-core.iso ARCTIAN_UEFI_EFI=$(UEFI_EFI) python3 tools/corepack.py

$(BUILD)/boot/stage1.bin: boot/stage1.asm
	@mkdir -p $(dir $@)
	$(NASM) -f bin -o $@ $<

$(BUILD)/boot/stage1_iso.bin: boot/stage1_iso.asm
	@mkdir -p $(dir $@)
	$(NASM) -f bin -o $@ $<

$(BUILD)/boot/stage2.bin: boot/stage2.asm
	@mkdir -p $(dir $@)
	$(NASM) -f bin -o $@ $<

$(BUILD)/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(COMMON) $(CORE_INCLUDES) -c -o $@ $<

$(BUILD)/%.o: %.asm
	@mkdir -p $(dir $@)
	$(NASM) -f elf64 -o $@ $<

$(BUILD)/%.o: %.S
	@mkdir -p $(dir $@)
	$(CC) $(COMMON) -c -o $@ $<

$(BUILD)/kernel_plus/drivers/iwl_fw.o: third_party/firmware/iwlwifi-so-a0-hr-b0-86.ucode

$(BUILD)/kernel_plus/system/bootanim_art.o: design/bootanim/logo.argb design/bootanim/title.argb

$(ISR_STUB_OBJ): main_kernel/isr.asm
	@mkdir -p $(dir $@)
	$(NASM) -f elf64 -o $@ $<

LIBGCC = $(shell $(CC) -print-libgcc-file-name)

MBEDTLS_CFLAGS = $(filter-out -Wall -Wextra,$(COMMON)) -w -I$(MBEDTLS_DIR)/include

$(BUILD)/mbedtls/%.o: $(MBEDTLS_DIR)/library/%.c
	@mkdir -p $(dir $@)
	$(CC) $(MBEDTLS_CFLAGS) -c -o $@ $<

$(MBEDTLS_LIB): $(MBEDTLS_OBJS)
	@mkdir -p $(dir $@)
	$(AR) rcs $@ $^

$(BUILD)/main_kernel/main_kernel.elf: $(MAIN_OBJS) main_kernel/linker.ld
	$(LD) -m elf_x86_64 -nostdlib -T main_kernel/linker.ld -o $@ $(MAIN_OBJS)
$(BUILD)/main_kernel/main_kernel.bin: $(BUILD)/main_kernel/main_kernel.elf
	$(OBJCOPY) -O binary $< $@

$(BUILD)/kernel_plus/kernel_plus.elf: $(KP_OBJS) $(MBEDTLS_LIB) kernel_plus/linker.ld
	$(LD) -m elf_x86_64 -nostdlib -T kernel_plus/linker.ld -o $@ $(KP_OBJS) $(MBEDTLS_LIB) $(LIBGCC)
$(BUILD)/kernel_plus/kernel_plus.bin: $(BUILD)/kernel_plus/kernel_plus.elf
	$(OBJCOPY) -O binary $< $@

# --- AP trampoline (SMP) ---
AP_TRAMP_BIN = build/ap_trampoline.bin

$(AP_TRAMP_BIN): kernel_plus/system/ap_trampoline.asm
	@mkdir -p $(dir $@)
	$(NASM) -f bin -o $@ $<

$(BUILD)/kernel_plus/system/apboot.o: $(AP_TRAMP_BIN) kernel_plus/system/apboot.c
	@mkdir -p $(dir $@)
	$(CC) $(COMMON) $(CORE_INCLUDES) -c -o $@ kernel_plus/system/apboot.c

# --- UEFI bootloader ---
UEFI_DIR    = boot/uefi
UEFI_SRCS   = $(wildcard $(UEFI_DIR)/*.c)
UEFI_ASMS   = $(wildcard $(UEFI_DIR)/*.asm)
UEFI_OBJS   = $(patsubst $(UEFI_DIR)/%.c,$(BUILD)/uefi/%.o,$(UEFI_SRCS)) \
              $(patsubst $(UEFI_DIR)/%.asm,$(BUILD)/uefi/%.o,$(UEFI_ASMS))
UEFI_EFI    = $(OUT_DIR)/uefi/BOOTX64.EFI
UEFI_CFLAGS = $(COMMON) -mabi=ms -fshort-wchar -I$(UEFI_DIR) -Iinclude/arctian

$(BUILD)/uefi/%.o: $(UEFI_DIR)/%.c
	@mkdir -p $(dir $@)
	$(CC) $(UEFI_CFLAGS) -c -o $@ $<

$(BUILD)/uefi/%.o: $(UEFI_DIR)/%.asm
	@mkdir -p $(dir $@)
	$(NASM) -f win64 -o $@ $<

efi: $(UEFI_EFI)

$(UEFI_EFI): $(UEFI_OBJS) $(UEFI_DIR)/linker.ld
	@mkdir -p $(dir $@)
	$(LD) -m i386pep -nostdlib --image-base=0x400000 --subsystem 10 \
	    -T $(UEFI_DIR)/linker.ld -o $@ $(UEFI_OBJS)

qemu: pack
	$(QEMU) -drive file=$(OUT_DIR)/arctian-core.img,format=raw -m 512M -smp 2 -nographic -no-reboot

qemu-iso: pack
	$(QEMU) -cdrom $(OUT_DIR)/arctian-core.iso -boot d -m 512M -smp 2 -nographic -no-reboot

clean:
	rm -rf $(OUT_DIR)
