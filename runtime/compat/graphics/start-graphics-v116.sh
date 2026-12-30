set -e
B=/busybox
R=/hmos-root
for n in gpucc-kalama msm_performance qcom_va_minidump coresight msm_kgsl; do
 mod=$(echo "$n" | $B tr - _); if ! $B grep -q "^$mod " /proc/modules; then $B insmod "$R/vendor_dlkm/lib/modules/$n.ko"; fi
done
nums=$($B cat /sys/class/kgsl/kgsl-3d0/dev)
if [ ! -c $R/dev/kgsl-3d0 ]; then $B mknod $R/dev/kgsl-3d0 c "${nums%:*}" "${nums#*:}"; fi
$B chown 0:1003 $R/dev/kgsl-3d0
# Native applications have per-app groups; KGSL enforces per-process contexts.
$B chmod 0666 $R/dev/kgsl-3d0
# Stage GPU clock floor for Turnip KGSL_PROP_PWR_CONSTRAINT (45% of max clock).
$B mkdir -p $R/compat/etc
echo 45 > $R/compat/etc/gpu_floor
$B chmod 0644 $R/compat/etc/gpu_floor
# Tune KGSL & CPU schedutil for bursty UI workloads without locking max clocks.
if [ -w /sys/class/kgsl/kgsl-3d0/devfreq/adrenoboost ]; then echo 1 > /sys/class/kgsl/kgsl-3d0/devfreq/adrenoboost || :; fi
if [ -w /sys/class/kgsl/kgsl-3d0/bus_split ]; then echo 0 > /sys/class/kgsl/kgsl-3d0/bus_split || :; fi
for p in /sys/devices/system/cpu/cpufreq/policy*/schedutil; do
 [ -w "$p/up_rate_limit_us" ] && echo 500 > "$p/up_rate_limit_us" || :
 [ -w "$p/down_rate_limit_us" ] && echo 20000 > "$p/down_rate_limit_us" || :
done
$B chroot $R /system/bin/param get sheng.debug.start.coredeps
$B sleep 2
$B chroot $R /system/bin/param set sheng.debug.start.render true
$B chroot $R /system/bin/param set sheng.debug.start.installs true
$B sleep 2
$B ps | $B grep -E 'host|render_service|accesstoken|installs'
$B ls -ld $R/data/service/el1/public/access_token
$B chroot $R /system/bin/hilog -x -T SAFWK | $B tail -15