#!/bin/sh
# Tests every kind of Wi-Fi sign-in against real access points on simulated radios.
# Needs qemu, busybox, hostapd, NetworkManager and an unpacked Ubuntu kernel: wifi-vm.sh KERNEL_ROOT
set -eu
kernel=$(realpath "$1")
here=$(dirname "$(realpath "$0")")
version=$(ls "$kernel/lib/modules")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/init/bin" "$work/init/mods" "$work/share"
cp "$(command -v busybox)" "$work/init/bin/"

for module in $(modprobe -d "$kernel" -S "$version" -a --show-depends \
    9pnet_virtio 9p overlay mac80211_hwsim ccm gcm cmac ctr gf128mul ghash-generic \
    virtio_pci arc4 des_generic md4 ecb 2>/dev/null | awk '$1 == "insmod" && !seen[$2]++ {print $2}'); do
    name=$(basename "$module" .ko.zst)
    zstd -qdf "$module" -o "$work/init/mods/$name.ko"
    echo "$name" >>"$work/init/mods/order"
done
cp "$here/wifi-guest.sh" "$here/wifi_client.py" "$work/share/"
cp -r "$here/../shell/vaporshell" "$work/share/"

cat >"$work/init/init" <<'I'
#!/bin/busybox sh
b=/bin/busybox
$b mkdir -p /proc /sys /dev /low /up /new
$b mount -t proc proc /proc; $b mount -t sysfs sys /sys; $b mount -t devtmpfs dev /dev
while read -r m; do
    case $m in mac80211_hwsim) $b insmod /mods/$m.ko radios=8 ;; *) $b insmod /mods/$m.ko ;; esac
done </mods/order 2>/dev/null
$b mount -t 9p -o trans=virtio,version=9p2000.L,ro,msize=262144,cache=loose root /low
$b mount -t tmpfs tmpfs /up; $b mkdir /up/u /up/w
$b mount -t overlay -o lowerdir=/low,upperdir=/up/u,workdir=/up/w overlay /new
$b mkdir -p /new/mnt/share; $b mount -t 9p -o trans=virtio,version=9p2000.L,ro share /new/mnt/share
for d in proc sys dev; do $b mount --move /$d /new/$d; done
exec $b switch_root /new /bin/bash /mnt/share/wifi-guest.sh
I
chmod +x "$work/init/init"
(cd "$work/init" && find . | cpio -o -H newc --quiet | gzip -1) >"$work/initrd"

qemu-system-x86_64 -accel tcg,thread=multi -cpu max -smp 3 -m 1500 -nographic -no-reboot -nic none \
    -kernel "$kernel"/boot/vmlinuz-* -initrd "$work/initrd" \
    -append "console=ttyS0 quiet panic=-1 ${WIFI_TEST_APPEND:-}" \
    -virtfs local,path=/,mount_tag=root,security_model=none,readonly=on,multidevs=remap \
    -virtfs local,path="$work/share",mount_tag=share,security_model=none,readonly=on \
    | stdbuf -oL tr -d '\r' | tee "$work/log"
grep -q '^DONE failures: 0' "$work/log"
