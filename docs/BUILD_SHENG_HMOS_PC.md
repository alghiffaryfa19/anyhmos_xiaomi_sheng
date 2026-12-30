# Panduan Build HarmonyOS PC untuk Xiaomi Pad 6S Pro (`sheng`)

Panduan ini merangkum langkah lengkap untuk membangun HarmonyOS 7 pada **Xiaomi Pad 6S Pro 12.4 (`sheng`, SM8550 / Adreno 740)** dari source `anyhmos_xiaomi_sheng`—termasuk optimasi GPU/CPU/prioritas ala **Droidmony**—serta cara menjalankan **HarmonyOS PC**.

---

## 1. Memilih Basis HarmonyOS PC (Opsi A vs Opsi B)

Ada dua cara menjalankan pengalaman HarmonyOS PC di `sheng`:

| Aspek | Opsi A: Donor `GEM-W00 7.0.0.130(SP12)` + PC Mode Default *(Direkomendasikan)* | Opsi B: Firmware Native MateBook Pro (`HAD-W24`, seperti Droidmony) |
| --- | --- | --- |
| **Kesiapan di repo ini** | **Siap pakai.** Seluruh 17 resep patch ELF (`patches/donor/gem-w00-130-sp12/`), skrip `prepare_130_patches.py`, dan `integrate_130_5os_ramdisk.py` sudah diverifikasi. | **Eksperimental.** Memerlukan pembuatan ulang resep patch ELF untuk binari `HAD-W24` (karena hash SHA-256 berbeda dari `GEM-W00`). |
| **Tampilan & Fitur** | Desktop multi-window PC Mode penuh (`settings.sceneboard.ispcmode=true`), tetap mendukung sentuhan layar penuh, 144Hz, Wi-Fi, audio, dan sensor `sheng`. | Lingkungan HarmonyOS PC murni (HiShell, desktop MateBook Pro), membutuhkan keyboard/mouse (atau keyboard virtual) karena fokus ke perangkat PC. |
| **Ukuran `super.img`** | ~11 GiB (pas dengan `tools/build_raw_super_lp.py`). | Firmware penuh ~12 GB; model LLM 4.7 GB (`/sys_prod/variant/region_comm/china/ai_model/llm`) wajib dibuang agar muat di partisi `super`. |

---

## 2. Persiapan Lingkungan Build (Ubuntu 22.04 / WSL2)

### 2.1 Instalasi Tool Host
```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential bc bison flex libssl-dev libelf-dev libncurses5 libtinfo5 \
  rsync kmod curl git python3 python3-pip gcc-aarch64-linux-gnu \
  libc6-dev-arm64-cross cmake pkg-config libdw-dev zlib1g-dev \
  erofs-utils lz4 meson ninja-build zstd

pip3 install --user pyelftools mako
```

### 2.2 Input Eksternal (Disiapkan Sendiri)
Repo ini tidak mendistribusikan firmware/SDK tertutup. Siapkan:
1. **HarmonyOS Native SDK `6.0.0.47`** (berisi `llvm/bin/clang`, `clang++`, `llvm-strip`, dan `sysroot`).
2. **Upstream sources** sesuai [external/upstream-sources.json](../external/upstream-sources.json):
   - **Mesa** commit `ea74a6339917390657db153cb9792f9ccac9f5ae` (siapkan **2 folder terpisah**: satu untuk Turnip, satu untuk Gallium/Zink).
   - **OpenHarmony** `drivers_hdf_core`, `commonlibrary_c_utils`, `communication_ipc`, `hiviewdfx_hilog`, `security_huks` (5.0.0), dan `bounds_checking_function`.
   - `libdrm.a` + header `libdrm` pada `$SHENG_STAGE`.
3. **Stock Xiaomi `sheng` (OS3.0.303.0.WNXCNXM)**:
   - `vendor_dlkm.img`, `boot_hmos.img`, `init_boot_hmos.img`, base `vendor_boot.img`, dan `bootconfig`.
4. **Donor HarmonyOS**:
   - **Opsi A**: Ekstrak `base/{system,sys_prod,chip_prod,vendor,preload,cust,version,anco_hmos}.img` dari `GEM-W00 7.0.0.111(SP12)` dan `GEM-W00 7.0.0.130(SP12)`.
   - **Opsi B**: Ekstrak image dari firmware MateBook Pro `HAD-W24 7.0.0.105(SP10)` (seperti yang digunakan Droidmony).

### 2.3 Variabel Lingkungan
```bash
export BUILD_ROOT="$HOME/hmos-build"
export SHENG_DEPS="/root/hmos-work/graphics-deps"
export SHENG_SDK="/root/hmos-work/sdk-6.0.0.47/installed/native"
export SHENG_UPSTREAM="$SHENG_DEPS/source"
export SHENG_STAGE="$SHENG_DEPS/stage"
export SHENG_DONOR_LINK="$PWD/work/donor-hdi-link"
export SHENG_BIONIC_LINK="$PWD/work/audio-bionic-v1/lib64"
export SHENG_PAL_INCLUDE="/root/hmos-reference/pal-sm8550-a13/inc"
export SHENG_ANDROID_CPP_HEADERS="/root/hmos-work/clang-prebuilt/clang-r450784e/include/c++/v1"
export SHENG_BT_VENDOR_LINK="$PWD/work/donor-bluetooth-v136/vendor/lib64"

mkdir -p "$BUILD_ROOT/pr12_build" "$BUILD_ROOT/out" "$BUILD_ROOT/work"
```

---

## 3. Build Komponen dari Source

### 3.1 Modul Kernel GKI 5.15.178 (`hmos-ipc.ko`)
Gunakan skrip resmi yang sama dengan CI [build-ipc-gki.yml](../.github/workflows/build-ipc-gki.yml):
```bash
SHENG_IPC_ARTIFACT_DIR="$BUILD_ROOT/ipc-artifacts" \
  bash tools/build_ipc_gki.sh "$PWD"
cp "$BUILD_ROOT/ipc-artifacts/hmos-ipc.ko" "$BUILD_ROOT/out/hmos-ipc.ko"
```

### 3.2 Compat Layer Utama (Display, Audio, Touch, VPU30, Security)
Sudah mencakup pengurangan overhead log pada [buffer_vdi.cpp](../compat/display/buffer_vdi.cpp) dan dukungan format pixel tambahan (`RGBA_1010102`, `RGBA16F`, `Y8`, `Y16`):
```bash
python3 tools/build_current.py \
  bootstrap init-entry \
  composer allocator display-wake display-mode \
  touch touch-launcher input-dispatch \
  audio-vdi audio-loader audio-manager audio-hdi audio-launcher audio-check \
  pal-server pal-lifecycle pd-mapper batterysecret-process \
  codec-omx tee-unavailable dcm-sw huks-hdi-sw \
  native_render_launcher native_brightness_launcher native_bundle_cli \
  --default-display-route 2 \
  --out "$BUILD_ROOT/pr12_build"
```

### 3.3 HUKS Core & Sensor / Motion HDI v1.1
```bash
# 1. Pure-software HUKS core
python3 tools/build_huks_core.py \
  --work-dir "$BUILD_ROOT/work" \
  --sdk "$SHENG_SDK" \
  --huks-src "$HUKS_SRC" \
  --bcf-src "$BCF_SRC" \
  --crypto-dir "$BUILD_ROOT/donor_inputs/system/lib64/chipset-sdk-sp" \
  --openssl-include "$OPENSSL_INC" \
  --udid "0123456789abcdef0123456789abcdef" \
  --out "$BUILD_ROOT/pr12_build/libhuks_engine_core_standard.z.so"

# 2. Sensor + Motion HDI (auto-rotate)
python3 tools/build_sensors.py \
  --sdk "$SHENG_SDK" \
  --generated "$SENSOR_GENERATED_INC" \
  --hdf "$HDF_INNER_API" \
  --public-headers "$OHOS_PUBLIC_INC" \
  --ipc-headers "$IPC_INC" \
  --registry-headers "$REG_INC" \
  --donor-libs "$DONOR_LIBS" \
  --system-libs "$SYSTEM_LIBS" \
  --begetutil "$LIBBEGETUTIL" \
  --output "$BUILD_ROOT/pr12_build/sensors"
```

### 3.4 Mesa Turnip (dengan KGSL Clock Floor ala Droidmony) & Gallium/Zink
Terapkan patch Mesa pada dua source tree Mesa `ea74a6339917390657db153cb9792f9ccac9f5ae` terpisah:

```bash
# 1. Turnip (Vulkan Adreno 740) + KGSL clock floor 45% & semaphore fix
python3 compat/graphics/apply_mesa.py --source "$MESA_TURNIP_SRC" --profile turnip
git -C "$MESA_TURNIP_SRC" apply --3way "$PWD/compat/graphics/mesa-turnip-kgsl-perf.patch"

# 2. Gallium/Zink (OpenGL ES di atas Vulkan)
python3 compat/graphics/apply_mesa.py --source "$MESA_ZINK_SRC" --profile gallium-egl
```

Konfigurasi Meson (menggunakan cross-file AArch64 OHOS SDK, `cpp_rtti=false`, `-femulated-tls`):
- **Turnip**: `-Dplatforms='' -Dgallium-drivers='' -Dvulkan-drivers=freedreno -Dfreedreno-kmds=kgsl -Dshader-cache=enabled`
  - Kompres output `libvulkan_freedreno.so` menjadi `$BUILD_ROOT/pr12_build/libvulkan_freedreno.so.gz`.
- **Gallium/Zink**: `-Dplatforms=ohos -Dgallium-drivers=zink -Dvulkan-drivers='' -Dshader-cache=enabled` (sertakan include `compat/graphics/dmabuf_sync/uapi`).
  - Paketkan runtime EGL/Zink menjadi `$BUILD_ROOT/pr12_build/zink-runtime-v126.tar.gz`.

> **Efek patch KGSL (`mesa-turnip-kgsl-perf.patch`)**: Saat konteks Vulkan aktif, Turnip membaca `/compat/etc/gpu_floor` (otomatis disiapkan `45` oleh [start-graphics-v116.sh](../runtime/compat/graphics/start-graphics-v116.sh)) sehingga clock GPU Adreno 740 tidak turun ke level terendah saat animasi/scrolling UI.

---

## 4. Mengaktifkan HarmonyOS PC

### Opsi A: PC Mode Default pada `GEM-W00 7.0.0.130(SP12)` (Paling Stabil)
1. Buka [runtime/compat/graphics/default_settings-pcmode.json](../runtime/compat/graphics/default_settings-pcmode.json) dan ubah nilai `settings.sceneboard.ispcmode` menjadi `"true"`:
   ```json
   {
     "name": "settings.sceneboard.ispcmode",
     "value": "true"
   }
   ```
   *(Pengaturan hibernasi `enable_hibernate` dan `hibernate_flag` sudah bernilai `"0"` seperti di Droidmony agar menu Power Off tidak macet 10 detik).*
2. Ekstrak donor & terapkan 17 resep patch ELF:
   ```bash
   python3 tools/prepare_130_patches.py \
     --d111 "$D111_EXTRACTED/base" \
     --d130 "$D130_EXTRACTED/base" \
     --out "$BUILD_ROOT"
   ```

### Opsi B: Memakai Firmware Native MateBook Pro (`HAD-W24`, seperti Droidmony)
Jika Anda ingin mengganti donor `super` dengan image **MateBook Pro (`HAD-W24 7.0.0.105 SP10`)** alih-alih `GEM-W00`, penyesuaian tambahan berikut wajib dilakukan (mengacu pada mekanisme PC di Droidmony):
1. **Buang model LLM 4.7 GB** sebelum memaketkan `sys_prod.img` ke `super.img`:
   - Hapus `/sys_prod/variant/region_comm/china/ai_model/llm` agar total `super.img` muat dalam batas `11.000 GiB` (`SUPER_BYTES = 11811160064`).
2. **Identitas perangkat di kernel cmdline / `bootconfig`**:
   - Tambahkan parameter model agar HarmonyOS memuat profil MateBook Pro (bukan fallback `ohos`):
     ```text
     devmodel=HAD-W24 certifiedModel=HAD-W24 vendorcountry=cn/china oemSn=<16-char-serial> ohos.boot.sn=<16-char-serial>
     ```
   - *(Pastikan cmdline tidak berakhir persis di salah satu nilai tersebut tanpa spasi/parameter penutup karena parser `init` HarmonyOS dapat memotong nilai terakhir).*
3. **Host & Library Khusus PC**:
   - Nonaktifkan/lewatkan HDF host yang tidak ada hardware-nya di `sheng`.
   - Sediakan stub library OpenCL bila ada layanan PC yang meminta `libOpenCL.so`.
   - Untuk mouse/touchpad eksternal, salin `pointer_motion_acceleration_config.json` (seperti di `Droidmony/overlay/multimodalinput/`) ke overlay `/vendor/etc/multimodalinput/` atau `/compat/etc/`.
4. **Relokasi Patch ELF**:
   - Karena binari `HAD-W24` memiliki offset/SHA-256 berbeda dengan `GEM-W00 7.0.0.130(SP12)`, 17 patch di `patches/donor/gem-w00-130-sp12/` harus di-port ulang ke binari `HAD-W24` sebelum dikemas ke `vendor_boot`.

---

## 5. Packing `super.img`, `vendor_boot`, dan ESP/Fastboot

### 5.1 Bangun `super` (11 GiB)
```bash
python3 tools/build_raw_super_lp.py \
  --d130 "$D130_EXTRACTED/base" \
  --vendor-dlkm "$VENDOR_DLKM_IMG" \
  --work "$BUILD_ROOT/work" \
  --out "$BUILD_ROOT/out"
```

### 5.2 Rakit `vendor_boot`
```bash
python3 tools/integrate_130_5os_ramdisk.py \
  --d111 "$D111_EXTRACTED" \
  --d130 "$D130_EXTRACTED" \
  --build-root "$BUILD_ROOT" \
  --base-vendor-boot "$BASE_VENDOR_BOOT" \
  --serial "SHENGPC000000001" \
  --udid "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
```

### 5.3 Paketkan untuk UEFI 5-OS ESP (Opsional)
```bash
python3 tools/pack_hmos_esp.py \
  --boot "$BUILD_ROOT/out/boot_hmos.img" \
  --vendor-boot "$BUILD_ROOT/out/vendor_boot_hmos_130_5os.img" \
  --init-boot "$BUILD_ROOT/out/init_boot_hmos.img" \
  --bootconfig "$LIVE_BOOTCONFIG" \
  --out-dir "$BUILD_ROOT/out/esp_harmonyos"
```

---

## 6. Flashing & Boot Pertama di Xiaomi Pad 6S Pro (`sheng`)

1. **Backup** `boot_a`, `init_boot_a`, `vendor_boot_a` bawaan terlebih dahulu.
2. **Pastikan slot aktif `a`** dan flash image dari mode Fastboot:
   ```bash
   fastboot set_active a
   fastboot flash boot_a "$BUILD_ROOT/out/boot_hmos.img"
   fastboot flash init_boot_a "$BUILD_ROOT/out/init_boot_hmos.img"
   fastboot flash vendor_boot_a "$BUILD_ROOT/out/vendor_boot_hmos_130_5os.img"
   fastboot flash super "$BUILD_ROOT/out/super_hmos_130.img"
   ```
   > **Jangan jalankan `fastboot erase userdata`** setelah memformat `ext4`, karena `erase` menghapus filesystem menjadi blok kosong dan membuat bootstrap gagal mount.
3. **Format `userdata` ke `ext4` di Recovery (TWRP)** *setelah* proses fastboot selesai (lihat [USERDATA.md](USERDATA.md)).
4. **Reboot ke sistem** dan tunggu sekitar **3 menit** pada boot pertama.

---

## 7. Build Otomatis via GitHub Actions

Repo ini kini memiliki dua workflow GitHub Actions:
- **Tahap 1 (Kernel GKI IPC)**: [.github/workflows/build-ipc-gki.yml](../.github/workflows/build-ipc-gki.yml) — membangun `hmos-ipc.ko`.
- **Tahap 2 (Compat Layer, PC Mode Overlay & Mesa Turnip)**: [.github/workflows/build-sheng-stage2.yml](../.github/workflows/build-sheng-stage2.yml) — dijalankan melalui **Actions → Build Sheng Stage 2 (Compat & Turnip) → Run workflow**:
  - Job **`static-tools`** langsung berjalan tanpa secret (membangun `hmos-probe`, `init`, `sheng-pd-mapper`, memvalidasi skrip runtime, dan menyiapkan `default_settings-pcmode.json` dengan `ispcmode=true` saat `enable_pc_mode` aktif).
  - Job **`ohos-compat`** dan **`mesa-turnip`** otomatis berjalan bila Anda mengisi secret repository `OHOS_SDK_URL` (atau parameter input `ohos_sdk_url` saat `Run workflow`) yang mengarah ke arsip HarmonyOS/OpenHarmony Native SDK Linux.
  - Opsional: isi secret `DONOR_LINK_URL` (tarball berisi `libc++.so` donor) untuk ikut membangun target C++ yang bergantung pada donor (`allocator`, `display-mode`, `touch`, `codec-omx`, `boot-vulkan`, `surface-post`).

---

## 8. Checklist Verifikasi Sumber
Sebelum mem-build atau memaketkan, jalankan pemeriksaan konsistensi repo:
```bash
python3 tools/verify_sources.py
```
