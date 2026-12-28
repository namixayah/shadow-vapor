#!/bin/bash
# The inside of the Wi-Fi test machine: access points with a sign-in server, then the client.
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
mount -t tmpfs tmpfs /run
mount -t tmpfs tmpfs /tmp
mkdir -p /run/dbus /run/wifi /run/NetworkManager
rm -rf /etc/NetworkManager/system-connections/* /var/lib/NetworkManager/*
ln -sf /proc/self/fd /dev/fd
mkdir -p /dev/pts && mount -t devpts devpts /dev/pts
ip link set lo up
/usr/lib/systemd/systemd-udevd --daemon
udevadm trigger && udevadm settle
cd /run/wifi || exit 1

make_cert() { # name subject issuer-options
    openssl req -newkey rsa:2048 -nodes -keyout "$1.key" -out "$1.csr" -subj "$2" 2>/dev/null
    openssl x509 -req -in "$1.csr" -CA ca.pem -CAkey ca.key -CAcreateserial -days 30 -out "$1.pem" \
        -extfile <(printf '%s\n' "$3") 2>/dev/null
}
openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 30 -subj "/CN=Test CA" 2>/dev/null
make_cert server "/CN=radius.example.org" "subjectAltName=DNS:radius.example.org
extendedKeyUsage=serverAuth"
make_cert client "/CN=sakura" "extendedKeyUsage=clientAuth"
cat >users <<'U'
"sakura" PEAP,TTLS,TLS,PWD "blossom9"
"sakura" MSCHAPV2,TTLS-PAP,TTLS-MSCHAPV2 "blossom9" [2]
U

n=1
ap() { # ssid extra-settings
    ip link set "wlan$n" up
    ip addr add "10.0.$n.1/24" dev "wlan$n"
    printf 'interface=wlan%s\ndriver=nl80211\nhw_mode=g\nchannel=%s\nssid=%s\n%s\n' \
        "$n" "$((n % 3 * 5 + 1))" "$1" "$2" >"ap$n.conf"
    hostapd -B "ap$n.conf" >"ap$n.log" 2>&1 || { echo "FAIL access point $1"; cat "ap$n.log"; }
    busybox udhcpd -S "$(printf 'start 10.0.%s.10\nend 10.0.%s.90\ninterface wlan%s\nlease_file /dev/null\n' "$n" "$n" "$n" >"dhcp$n"; echo "dhcp$n")" 2>/dev/null
    n=$((n + 1))
}
wpa2='wpa=2
rsn_pairwise=CCMP'
ap open ""
ap home "$wpa2
wpa_key_mgmt=WPA-PSK
wpa_passphrase=correct-horse"
ap home3 "$wpa2
wpa_key_mgmt=SAE
ieee80211w=2
sae_password=correct-horse"
ap owe "$wpa2
wpa_key_mgmt=OWE
ieee80211w=2"
ap office "$wpa2
wpa_key_mgmt=WPA-EAP
ieee8021x=1
eap_server=1
eap_user_file=/run/wifi/users
ca_cert=/run/wifi/ca.pem
server_cert=/run/wifi/server.pem
private_key=/run/wifi/server.key
pwd_group=19"
ap hidden "$wpa2
ignore_broadcast_ssid=1
wpa_key_mgmt=WPA-PSK
wpa_passphrase=correct-horse"

mkdir -p /etc/NetworkManager/conf.d
cat >/etc/NetworkManager/NetworkManager.conf <<'C'
[main]
plugins=keyfile
dhcp=internal
no-auto-default=*
[connectivity]
enabled=false
[keyfile]
unmanaged-devices=except:interface-name:wlan0
[device]
wifi.scan-rand-mac-address=no
C
rm -f /usr/lib/NetworkManager/conf.d/* /etc/NetworkManager/conf.d/*
dbus-daemon --system --fork
wpa_supplicant -u -B -f /run/wifi/supplicant.log
NetworkManager --log-level=INFO >/run/wifi/nm.log 2>&1
for _ in $(seq 30); do nmcli -t -f RUNNING general 2>/dev/null | grep -q '^running' && break; sleep 1; done
cd /mnt/share && PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3.12 wifi_client.py 2>&1
if grep -q verbose /proc/cmdline; then
    tail -40 /run/wifi/nm.log; tail -20 /run/wifi/supplicant.log; cat /run/wifi/ap*.log | tail -20
fi
sync; echo o >/proc/sysrq-trigger; sleep 5
