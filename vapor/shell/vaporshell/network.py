"""Wi-Fi, wired and VPN connections through NetworkManager. No screen code here."""

import os
import uuid
from dataclasses import dataclass

from gi.repository import NM, GLib, GObject

OPEN, OWE, WEP, PSK, SAE, EAP, EAP192 = "open", "owe", "wep", "psk", "sae", "eap", "eap192"
SECURITY_NAMES = {
    OPEN: "Open",
    OWE: "Open, encrypted",
    WEP: "WEP, not safe",
    PSK: "Password",
    SAE: "Password, WPA3",
    EAP: "Work or school",
    EAP192: "Work or school, 192-bit",
}

# NM80211ApSecurityFlags
_KEY_PSK, _KEY_8021X, _KEY_SAE = 0x100, 0x200, 0x400
_KEY_OWE, _KEY_OWE_TM, _KEY_EAP192 = 0x800, 0x1000, 0x2000

EAP_METHODS = {
    "peap": "User name and password (PEAP)",
    "ttls": "User name and password (TTLS)",
    "tls": "Certificate (TLS)",
    "pwd": "User name and password (PWD)",
}
INNER_METHODS = {"peap": ["mschapv2", "gtc", "md5"], "ttls": ["mschapv2", "pap", "mschap", "chap"]}

FAILURES = {
    NM.DeviceStateReason.NO_SECRETS: "The password was not accepted.",
    NM.DeviceStateReason.SUPPLICANT_DISCONNECT: "The network refused the sign-in.",
    NM.DeviceStateReason.SUPPLICANT_CONFIG_FAILED: "The sign-in settings do not fit this network.",
    NM.DeviceStateReason.SUPPLICANT_FAILED: "The sign-in failed.",
    NM.DeviceStateReason.SUPPLICANT_TIMEOUT: "The network did not answer the sign-in.",
    NM.DeviceStateReason.IP_CONFIG_UNAVAILABLE: "Joined, but the network gave no address.",
    NM.DeviceStateReason.DHCP_FAILED: "Joined, but the network gave no address.",
    NM.DeviceStateReason.SSID_NOT_FOUND: "The network is out of range.",
}
PASSWORD_FAILURES = {
    NM.DeviceStateReason.NO_SECRETS,
    NM.DeviceStateReason.SUPPLICANT_DISCONNECT,
    NM.DeviceStateReason.SUPPLICANT_FAILED,
    NM.DeviceStateReason.SUPPLICANT_TIMEOUT,
}


class NetworkError(Exception):
    """Something the person can act on, worded for them."""


@dataclass
class Network:
    ssid: str
    security: str
    strength: int
    active: bool
    saved: "NM.RemoteConnection | None"
    access_point: "NM.AccessPoint | None"


def security_of(flags, wpa, rsn):
    """The kind of sign-in an access point wants, from its three flag words."""
    keys = int(wpa) | int(rsn)
    if keys & _KEY_EAP192 and not keys & _KEY_8021X:
        return EAP192
    if keys & _KEY_8021X:
        return EAP
    if keys & _KEY_PSK:
        return PSK
    if keys & _KEY_SAE:
        return SAE
    if keys & (_KEY_OWE | _KEY_OWE_TM):
        return OWE
    return WEP if int(flags) & 0x1 else OPEN


def ssid_text(data):
    return NM.utils_ssid_to_utf8(data.get_data()) if data else ""


def _file_value(path):
    full = os.path.abspath(os.path.expanduser(path.strip()))
    if not os.path.isfile(full):
        raise NetworkError(f"There is no file at {full}.")
    return GLib.Bytes.new(b"file://" + os.fsencode(full) + b"\0")


def _enterprise(answers):
    """802.1X settings. Answers: method, inner, identity, password, anonymous, domain,
    check ("system", "file" or "none"), ca, certificate, key, key_password."""
    method = answers.get("method", "peap")
    if method not in EAP_METHODS:
        raise NetworkError(f"{method} is not a sign-in method.")
    if not answers.get("identity"):
        raise NetworkError("Type your user name.")
    setting = NM.Setting8021x.new()
    setting.add_eap_method(method)
    setting.set_property("identity", answers["identity"])
    if answers.get("anonymous"):
        setting.set_property("anonymous-identity", answers["anonymous"])

    if method != "pwd":
        check = answers.get("check", "system")
        if check == "file":
            setting.set_property("ca-cert", _file_value(answers.get("ca", "")))
        elif check == "system":
            setting.set_property("system-ca-certs", True)
            # Any company can get a certificate from the system list, so its name must match too.
            if not answers.get("domain"):
                raise NetworkError("Type the server's name, or choose a certificate file.")
        if answers.get("domain"):
            setting.set_property("domain-suffix-match", answers["domain"])

    if method == "tls":
        setting.set_property("client-cert", _file_value(answers.get("certificate", "")))
        setting.set_property("private-key", _file_value(answers.get("key") or answers["certificate"]))
        if answers.get("key_password"):
            setting.set_property("private-key-password", answers["key_password"])
        else:
            setting.set_property("private-key-password-flags", NM.SettingSecretFlags.NOT_REQUIRED)
        return setting

    if not answers.get("password"):
        raise NetworkError("Type your password.")
    setting.set_property("password", answers["password"])
    if method in INNER_METHODS:
        inner = answers.get("inner") or INNER_METHODS[method][0]
        if inner not in INNER_METHODS[method]:
            raise NetworkError(f"{inner} does not work with {method.upper()}.")
        setting.set_property("phase2-auth", inner)
    return setting


def make_profile(ssid, security, answers=None, hidden=False):
    """A NetworkManager profile for a Wi-Fi network, checked before it is used."""
    answers = answers or {}
    profile = NM.SimpleConnection.new()
    general = NM.SettingConnection.new()
    general.set_property("id", ssid)
    general.set_property("uuid", str(uuid.uuid4()))
    general.set_property("type", "802-11-wireless")
    profile.add_setting(general)

    wireless = NM.SettingWireless.new()
    wireless.set_property("ssid", GLib.Bytes.new(ssid.encode()))
    wireless.set_property("hidden", hidden)
    profile.add_setting(wireless)

    if security != OPEN:
        profile.add_setting(_security_setting(security, answers))
    if security in (EAP, EAP192):
        profile.add_setting(_enterprise(answers))
    try:
        profile.verify()
    except GLib.Error as error:
        raise NetworkError(_plain(error)) from error
    return profile


def _security_setting(security, answers):
    setting = NM.SettingWirelessSecurity.new()
    password = answers.get("password", "")
    if security == PSK:
        if not 8 <= len(password.encode()) <= 64:
            raise NetworkError("The password has at least 8 characters.")
        setting.set_property("key-mgmt", "wpa-psk")
        setting.set_property("psk", password)
    elif security == SAE:
        if not password:
            raise NetworkError("Type the password.")
        setting.set_property("key-mgmt", "sae")
        setting.set_property("psk", password)
    elif security == OWE:
        setting.set_property("key-mgmt", "owe")
    elif security == WEP:
        setting.set_property("key-mgmt", "none")
        setting.set_wep_key(0, password)
    elif security == EAP:
        setting.set_property("key-mgmt", "wpa-eap")
    elif security == EAP192:
        setting.set_property("key-mgmt", "wpa-eap-suite-b-192")
        setting.set_property("pmf", NM.SettingWirelessSecurityPmf.REQUIRED)
    return setting


def _plain(error):
    return error.message.split(": ", 1)[-1].rstrip(".") + "."


class Networks:
    """Everything the desktop needs to know and do about connections."""

    def __init__(self, on_change=lambda: None):
        self.client = NM.Client.new(None)
        self._on_change = on_change
        for signal in ("notify::active-connections", "notify::wireless-enabled",
                       "notify::connectivity", "notify::devices", "connection-added",
                       "connection-removed", "notify::nm-running"):
            self.client.connect(signal, lambda *_: on_change())

    # Looking

    def wifi_device(self):
        for device in self.client.get_devices():
            if isinstance(device, NM.DeviceWifi):
                return device
        return None

    def wifi_problem(self):
        """Why there is no list of networks, or None if there should be one."""
        if not self.client.get_nm_running():
            return "NetworkManager is not running."
        device = self.wifi_device()
        if not device:
            return "No Wi-Fi adapter was found."
        if not self.client.wireless_hardware_get_enabled():
            return "Wi-Fi is turned off by a key or switch on the computer."
        if not self.client.wireless_get_enabled():
            return "Wi-Fi is off."
        if device.get_state() == NM.DeviceState.UNMANAGED:
            return "Another program is in charge of the Wi-Fi adapter."
        return None

    def saved_for(self, ssid):
        for profile in self.client.get_connections():
            wireless = profile.get_setting_wireless()
            if wireless and wireless.get_ssid() and ssid_text(wireless.get_ssid()) == ssid:
                return profile
        return None

    def list(self):
        """Networks in range, the active one first, then the strongest."""
        device = self.wifi_device()
        if not device:
            return []
        active = device.get_active_access_point()
        active_ssid = ssid_text(active.get_ssid()) if active else None
        best = {}
        for point in device.get_access_points():
            ssid = ssid_text(point.get_ssid())
            if ssid and (ssid not in best or point.get_strength() > best[ssid].strength):
                security = security_of(point.get_flags(), point.get_wpa_flags(), point.get_rsn_flags())
                best[ssid] = Network(ssid, security, point.get_strength(), ssid == active_ssid,
                                     self.saved_for(ssid), point)
        return sorted(best.values(), key=lambda n: (not n.active, -n.strength, n.ssid))

    def summary(self):
        """A few words for the top bar."""
        primary = self.client.get_primary_connection()
        if not primary:
            busy = self.client.get_activating_connection()
            return f"Joining {busy.get_id()}" if busy else "Offline"
        if self.needs_sign_in():
            return f"{primary.get_id()}, sign in"
        return "Wired" if primary.get_connection_type() == "802-3-ethernet" else primary.get_id()

    def needs_sign_in(self):
        return self.client.get_connectivity() == NM.ConnectivityState.PORTAL

    def vpns(self):
        active = {a.get_uuid(): a for a in self.client.get_active_connections()}
        return [(p, active.get(p.get_uuid())) for p in self.client.get_connections()
                if p.get_connection_type() in ("vpn", "wireguard")]

    # Doing. Each one calls done(message), with None when it worked.

    def scan(self, done=lambda message: None):
        device = self.wifi_device()
        if not device:
            done("No Wi-Fi adapter was found.")
            return

        def finished(source, result):
            try:
                source.request_scan_finish(result)
                done(None)
            except GLib.Error as error:
                done(_plain(error))

        device.request_scan_async(None, finished)

    def set_wifi(self, on):
        self.client.wireless_set_enabled(on)

    def join(self, network, answers, done):
        """Joins with new answers, or with the saved profile when there are none."""
        if network.saved and answers is None:
            self._activate(network.saved, self.wifi_device(), done)
            return
        try:
            profile = make_profile(network.ssid, network.security, answers,
                                   hidden=network.access_point is None)
        except NetworkError as error:
            done(str(error))
            return
        # One try, so a wrong password is reported at once. A profile that works gets the usual retries.
        profile.get_setting_connection().set_property("auth-retries", 1)
        old = network.saved
        path = network.access_point.get_path() if network.access_point else None

        def added(client, result):
            try:
                active = client.add_and_activate_connection_finish(result)
            except GLib.Error as error:
                done(_plain(error))
                return
            new = active.get_connection()

            def joined(message):
                if not message:
                    general = new.get_setting_connection()
                    general.set_property("auth-retries", -1)
                    new.commit_changes_async(True, None, None)
                # Keep whichever profile works: the new one, or the one from before.
                loser = new if message else old
                if loser:
                    loser.delete_async(None, None)
                done(message)

            self._watch(active, joined)

        self.client.add_and_activate_connection_async(profile, self.wifi_device(), path, None, added)

    def _activate(self, profile, device, done):
        def activated(client, result):
            try:
                active = client.activate_connection_finish(result)
            except GLib.Error as error:
                done(_plain(error))
                return
            self._watch(active, done)

        self.client.activate_connection_async(profile, device, None, None, activated)

    def _watch(self, active, done):
        """Waits until a connection is up or has failed."""
        devices = active.get_devices()
        device = devices[0] if devices else None
        reasons = []
        handlers = []

        def finish(message):
            for source, handler in handlers:
                # NM.Device has a disconnect() of its own, so this one is named in full.
                GObject.signal_handler_disconnect(source, handler)
            handlers.clear()
            done(message)
            self._on_change()

        def device_changed(_device, _new, _old, reason):
            reasons.append(NM.DeviceStateReason(reason))

        def changed(*_):
            state = active.get_state()
            if state == NM.ActiveConnectionState.ACTIVATED:
                finish(None)
            elif state == NM.ActiveConnectionState.DEACTIVATED:
                known = [FAILURES[r] for r in reasons if r in FAILURES]
                finish(known[0] if known else "Could not connect.")

        if device:
            handlers.append((device, device.connect("state-changed", device_changed)))
        handlers.append((active, active.connect("notify::state", changed)))
        changed_now = active.get_state()
        if changed_now in (NM.ActiveConnectionState.ACTIVATED, NM.ActiveConnectionState.DEACTIVATED):
            changed()

    def set_vpn(self, profile, active, done):
        if active:
            self.client.deactivate_connection_async(active, None, None)
            done(None)
        else:
            self._activate(profile, None, done)

    def leave(self):
        device = self.wifi_device()
        if device:
            device.disconnect_async(None, None)

    def forget(self, profile):
        profile.delete_async(None, None)
