#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键构建 SmartCupReminder-V2 可烧录固件。

流程:
  1. 检查/拉取 LVGL 子模块 (F405_CUP_MAT_V2/Lvgl)
  2. Keil UV4 编译 bootloader (target F405_CUP_MAT_V2)
  3. Keil UV4 编译 app        (target F405_CUP_MAT_V2, 即 Release)
  4. app hex -> bin，用 Python 复刻 binSignature.c 算法签名
     （仓库预编译的 signature.exe 缺 DLL 无法运行，故在此用 Python 实现，
      已用官方 V2.2 Release.bin 反算验证 CRC 一致）
  5. 签名 bin -> hex(@0x08010000)，与 bootloader hex 合并
  6. 拷贝产物到 SOFTWARE/RELEASE_FIRMWARE/V2.2/
  7. 校验 merged hex 的 tag 与 CRC

用法:
  py -3 build_release.py              # 完整构建
  py -3 build_release.py --no-boot    # 跳过 bootloader（仅改 app 时更快）
  py -3 build_release.py --version 0x00000202   # 指定版本号（默认 0x00000201）
"""
import os
import sys
import struct
import shutil
import subprocess
import argparse
import tempfile

REPO = os.path.dirname(os.path.abspath(__file__))

APP_PROJ  = os.path.join(REPO, r"SOFTWARE\F405_CUP_MAT_V2\MDK-ARM\F405_CUP_MAT_V2.uvprojx")
BOOT_PROJ = os.path.join(REPO, r"SOFTWARE\F405_BOOTLOADER\MDK-ARM\F405_CUP_MAT_V2.uvprojx")
APP_HEX   = os.path.join(REPO, r"SOFTWARE\F405_CUP_MAT_V2\MDK-ARM\F405_CUP_MAT_V2\F405_CUP_MAT_V2.hex")
BOOT_HEX  = os.path.join(REPO, r"SOFTWARE\F405_BOOTLOADER\MDK-ARM\F405_CUP_MAT_V2\F405_CUP_MAT_Bootloader.hex")
OUT_DIR   = os.path.join(REPO, r"SOFTWARE\RELEASE_FIRMWARE\V2.2")
LVGL_H    = os.path.join(REPO, r"SOFTWARE\F405_CUP_MAT_V2\Lvgl\lvgl.h")
WORK      = os.path.join(tempfile.gettempdir(), "cupmat_build")

DEFAULT_VERSION = 0x00000201

# ---------------- 工具探测 ----------------
def find_uv4():
    cands = []
    try:
        import winreg
        for hive, sub in [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Keil\Products\MDK"),
                          (winreg.HKEY_CURRENT_USER, r"Software\Keil\Products\MDK")]:
            try:
                with winreg.OpenKey(hive, sub) as k:
                    val, _ = winreg.QueryValueEx(k, "Path")
                    # Path 形如 ...\Keil_v5\ARM，UV4 在同级 UV4 目录
                    root = val[:-4] if val.upper().endswith("\\ARM") else val
                    cands.append(os.path.join(root, "UV4", "UV4.exe"))
            except OSError:
                pass
    except ImportError:
        pass
    cands += [
        os.path.expandvars(r"%LOCALAPPDATA%\Keil_v5\UV4\UV4.exe"),
        r"C:\Keil_v5\UV4\UV4.exe",
        r"C:\Keil\UV4\UV4.exe",
        r"C:\Program Files\Keil_v5\UV4\UV4.exe",
        r"C:\Program Files (x86)\Keil_v5\UV4\UV4.exe",
        r"D:\Keil_v5\UV4\UV4.exe",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None

def ensure_intelhex():
    try:
        import intelhex  # noqa: F401
        return True
    except ImportError:
        print(">> intelhex 未安装，尝试自动安装 ...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "intelhex"])
        return r.returncode == 0

def ensure_submodule():
    if os.path.isfile(LVGL_H):
        print(">> LVGL 子模块已就绪，跳过。")
        return True
    git = shutil.which("git")
    if not git:
        print("!! 未找到 git，无法自动拉取 LVGL 子模块。请手动执行: git submodule update --init --recursive")
        return False
    print(">> LVGL 子模块缺失，执行 git submodule update --init --recursive ...")
    r = subprocess.run([git, "-C", REPO, "submodule", "update", "--init", "--recursive"])
    return r.returncode == 0 and os.path.isfile(LVGL_H)

# ---------------- CRC32（与 signature_prj/App/binSignature.c 完全一致） ----------------
def calc_crc32(buf):
    crc = 0xFFFFFFFF
    for b in buf:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xEDB88320) if (crc & 1) else (crc >> 1)
            crc &= 0xFFFFFFFF
    return crc ^ 0xFFFFFFFF

# ---------------- Keil 编译 ----------------
def keil_build(uv4, proj, target, logpath, rebuild=True):
    action = "-r" if rebuild else "-b"
    print(">> Keil 编译: %s (target=%s) ..." % (os.path.basename(proj), target))
    r = subprocess.run([uv4, action, proj, "-t", target, "-j0", "-o", logpath])
    ok = False
    if os.path.isfile(logpath):
        for enc in ("utf-16", "utf-8", "gbk", "latin-1"):
            try:
                txt = open(logpath, encoding=enc, errors="ignore").read()
                break
            except Exception:
                txt = ""
        err_cnt = txt.count("error:") + txt.count("Error:")
        print("   UV4 exit=%d, 错误数=%d" % (r.returncode, err_cnt))
        ok = ("0 Error(s)" in txt) and (err_cnt == 0)
    return ok

# ---------------- 签名 + 合并 ----------------
def sign_and_merge(version):
    from intelhex import IntelHex
    os.makedirs(WORK, exist_ok=True)

    # 1. app hex -> bin (基址必须 0x08010000)，4 字节对齐
    ih = IntelHex(); ih.loadhex(APP_HEX)
    print(">> app hex: 0x%08X .. 0x%08X" % (ih.minaddr(), ih.maxaddr()))
    if ih.minaddr() != 0x08010000:
        raise RuntimeError("app 基址不是 0x08010000: 0x%X" % ih.minaddr())
    ih.padding = 0xFF
    bin_path = os.path.join(WORK, "app.bin")
    ih.tobinfile(bin_path)
    data = bytearray(open(bin_path, "rb").read())
    while len(data) % 4:
        data.append(0xFF)
    print(">> app bin 大小: %d" % len(data))

    # 2. 签名（复刻 bin_signature）
    if data[1024:1036] != b"LIME-TAG-ST\x00":
        raise RuntimeError("app bin tag head 错误")
    if data[1052:1056] != b"END\x00":
        raise RuntimeError("app bin tag end 错误")
    app_len = len(data)
    struct.pack_into("<I", data, 1024 + 12, version)
    struct.pack_into("<I", data, 1024 + 16, app_len)
    app_crc = calc_crc32(bytes(data[0:1024]) + bytes(data[1056:app_len]))
    struct.pack_into("<I", data, 1024 + 20, app_crc)
    tag_crc = calc_crc32(bytes(data[1024:1024 + 24]))
    struct.pack_into("<I", data, 1024 + 24, tag_crc)
    signed_bin = os.path.join(WORK, "app_signed.bin")
    open(signed_bin, "wb").write(bytes(data))
    print(">> 签名: version=0x%08X app_len=%d app_crc=0x%08X tag_crc=0x%08X"
          % (version, app_len, app_crc, tag_crc))

    # 3. 校验
    tag = bytes(data[1024:1056])
    v, al, ac, tc = struct.unpack("<IIII", tag[12:28])
    if ac == 0xFFFFFFFF or tc == 0xFFFFFFFF:
        raise RuntimeError("tag 未签名")
    if calc_crc32(bytes(data[0:1024]) + bytes(data[1056:al])) != ac:
        raise RuntimeError("app_crc 校验失败")
    if calc_crc32(tag[0:24]) != tc:
        raise RuntimeError("tag_crc 校验失败")
    print(">> 校验: app_crc OK, tag_crc OK")

    # 4. signed bin -> hex @0x08010000
    ih2 = IntelHex(); ih2.loadbin(signed_bin, offset=0x08010000)
    signed_hex = os.path.join(WORK, "app_signed.hex")
    ih2.write_hex_file(signed_hex)

    # 5. 合并 boot + app
    merged = IntelHex(); merged.loadhex(BOOT_HEX)
    print(">> boot hex: 0x%08X .. 0x%08X" % (merged.minaddr(), merged.maxaddr()))
    app_part = IntelHex(); app_part.loadhex(signed_hex)
    if set(merged.addresses()) & set(app_part.addresses()):
        raise RuntimeError("bootloader 与 app 地址重叠")
    merged.merge(app_part)
    os.makedirs(OUT_DIR, exist_ok=True)
    out_hex = os.path.join(OUT_DIR, "F405_Release_Merged.hex")
    merged.write_hex_file(out_hex)

    # 6. 拷贝产物
    shutil.copyfile(BOOT_HEX,  os.path.join(OUT_DIR, "F405_CUP_MAT_Bootloader.hex"))
    shutil.copyfile(signed_hex, os.path.join(OUT_DIR, "F405_CUP_MAT_V2_Release.hex"))
    shutil.copyfile(signed_bin, os.path.join(OUT_DIR, "F405_CUP_MAT_V2_Release.bin"))

    # 7. 终检 merged hex
    fm = IntelHex(); fm.loadhex(out_hex)
    fm.padding = 0xFF
    m_tag = fm.tobinstr(start=0x08010400, end=0x0801041F)
    v2, al2, ac2, tc2 = struct.unpack("<IIII", m_tag[12:28])
    if ac2 != app_crc or tc2 != tag_crc:
        raise RuntimeError("merged hex 中的 tag 与签名 bin 不一致")
    print(">> merged 范围: 0x%08X .. 0x%08X" % (fm.minaddr(), fm.maxaddr()))
    print(">> merged tag: version=0x%08X app_len=%d app_crc=0x%08X tag_crc=0x%08X"
          % (v2, al2, ac2, tc2))
    return out_hex

# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="一键构建 SmartCupReminder-V2 可烧录固件")
    ap.add_argument("--no-boot", action="store_true", help="跳过 bootloader 编译（仅改 app 时用）")
    ap.add_argument("--no-app",  action="store_true", help="跳过 app 编译（仅重签名/合并时用）")
    ap.add_argument("--version", default="0x%08X" % DEFAULT_VERSION,
                    help="固件版本号 hex，默认 0x%08X" % DEFAULT_VERSION)
    args = ap.parse_args()

    version = int(args.version, 16)
    os.makedirs(WORK, exist_ok=True)
    log_app  = os.path.join(WORK, "build_app.log")
    log_boot = os.path.join(WORK, "build_boot.log")

    print("==== SmartCupReminder-V2 一键构建 ====")
    print("仓库: %s" % REPO)

    if not ensure_submodule():
        return 2
    if not ensure_intelhex():
        print("!! intelhex 安装失败，请手动: py -3 -m pip install intelhex")
        return 2

    uv4 = find_uv4()
    if not uv4:
        print("!! 未找到 Keil UV4 (UV4.exe)。请确认已安装 Keil MDK。")
        return 2
    print(">> UV4: %s" % uv4)

    if not args.no_boot:
        if not keil_build(uv4, BOOT_PROJ, "F405_CUP_MAT_V2", log_boot, rebuild=True):
            print("!! bootloader 编译失败，日志: %s" % log_boot)
            return 1
        print("   bootloader 编译成功: %s" % BOOT_HEX)
    else:
        print(">> 跳过 bootloader 编译（使用现有: %s）" % BOOT_HEX)
        if not os.path.isfile(BOOT_HEX):
            print("!! 现有 bootloader hex 不存在，请去掉 --no-boot")
            return 1

    if not args.no_app:
        if not keil_build(uv4, APP_PROJ, "F405_CUP_MAT_V2", log_app, rebuild=True):
            print("!! app 编译失败，日志: %s" % log_app)
            return 1
        print("   app 编译成功: %s" % APP_HEX)
    else:
        print(">> 跳过 app 编译（使用现有: %s）" % APP_HEX)
        if not os.path.isfile(APP_HEX):
            print("!! 现有 app hex 不存在，请去掉 --no-app")
            return 1

    out = sign_and_merge(version)

    print("\n==== 构建完成 ====")
    print("可烧录固件: %s" % out)
    print("（用 STM32CubeProgrammer 全片擦除后烧录此 merged hex 即可）")
    return 0

if __name__ == "__main__":
    sys.exit(main())
