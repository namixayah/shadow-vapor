"""Which app opens what, and the service other apps use to show a file in its folder."""

from gi.repository import Gio, GLib

KINDS = [
    ("Web pages", ["x-scheme-handler/https", "x-scheme-handler/http", "text/html", "application/xhtml+xml"]),
    ("Email", ["x-scheme-handler/mailto"]),
    ("Pictures", ["image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml", "image/avif", "image/heic", "image/tiff", "image/bmp"]),
    ("Videos", ["video/mp4", "video/x-matroska", "video/webm", "video/quicktime", "video/x-msvideo", "video/mpeg"]),
    ("Music", ["audio/mpeg", "audio/flac", "audio/ogg", "audio/x-vorbis+ogg", "audio/x-opus+ogg", "audio/mp4", "audio/x-wav"]),
    ("PDFs", ["application/pdf"]),
    ("Text", ["text/plain", "text/markdown", "application/json", "application/x-shellscript"]),
    ("Archives", ["application/zip", "application/x-compressed-tar", "application/x-xz-compressed-tar", "application/x-7z-compressed", "application/x-tar"]),
    ("Folders", ["inode/directory"]),
]


def chosen(types):
    return Gio.AppInfo.get_default_for_type(types[0], False)


def choices(types):
    """Every app that says it can open the first type, without doubles."""
    found = {}
    for app in Gio.AppInfo.get_all_for_type(types[0]):
        found.setdefault(app.get_id(), app)
    return sorted(found.values(), key=lambda app: app.get_display_name().lower())


def choose(app, types):
    """Only for the types that the app can open. The first one always counts."""
    able = set(app.get_supported_types() or [])
    for kind in types:
        if kind == types[0] or kind in able:
            app.set_as_default_for_type(kind)


_NAME = "org.freedesktop.FileManager1"
_INTERFACE = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{_NAME}">
<method name="ShowFolders"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
<method name="ShowItems"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
<method name="ShowItemProperties"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>""").interfaces[0]


class ShowInFolder:
    """Answers "Show in folder" of browsers and other apps. show(path) gets the file or folder."""

    def __init__(self, show):
        self._show = show
        Gio.bus_own_name(Gio.BusType.SESSION, _NAME, Gio.BusNameOwnerFlags.REPLACE, self._ready, None, None)

    def _ready(self, bus, _name):
        bus.register_object("/org/freedesktop/FileManager1", _INTERFACE, self._called, None, None)

    def _called(self, _bus, _sender, _path, _interface, _method, arguments, call):
        for uri in arguments.unpack()[0][:1]:
            path = Gio.File.new_for_uri(uri).get_path()
            if path:
                self._show(path)
        call.return_value(GLib.Variant("()", ()))
