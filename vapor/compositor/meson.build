project('vapor', 'c', version: '0.1.0', license: 'MIT', meson_version: '>=1.3',
  default_options: ['c_std=gnu11', 'warning_level=2', 'werror=true', 'buildtype=debugoptimized'])

cc = meson.get_compiler('c')
add_project_arguments(cc.get_supported_arguments('-D_GNU_SOURCE', '-DWLR_USE_UNSTABLE',
  '-Wno-unused-parameter', '-Wshadow', '-Wmissing-prototypes') + ['-DVAPOR_VERSION="' + meson.project_version() + '"'], language: 'c')

wayland = dependency('wayland-server', version: '>=1.23')
protocols = dependency('wayland-protocols', version: '>=1.41')
scanner = find_program(dependency('wayland-scanner').get_variable('wayland_scanner'))
xml = protocols.get_variable('pkgdatadir')

headers = []
foreach file : [
  xml / 'stable/xdg-shell/xdg-shell.xml',
  xml / 'staging/cursor-shape/cursor-shape-v1.xml',
  xml / 'staging/ext-image-copy-capture/ext-image-copy-capture-v1.xml',
  xml / 'staging/content-type/content-type-v1.xml',
  xml / 'staging/tearing-control/tearing-control-v1.xml',
  xml / 'unstable/pointer-constraints/pointer-constraints-unstable-v1.xml',
  xml / 'unstable/text-input/text-input-unstable-v3.xml',
  'protocols/input-method-unstable-v2.xml',
  'protocols/wlr-layer-shell-unstable-v1.xml',
  'protocols/wlr-output-power-management-unstable-v1.xml',
]
  headers += custom_target(input: file, output: '@BASENAME@-protocol.h',
    command: [scanner, 'server-header', '@INPUT@', '@OUTPUT@'])
endforeach

executable('vapor',
  ['src/main.c', 'src/output.c', 'src/input.c', 'src/window.c', 'src/stack.c', 'src/layer.c',
   'src/lock.c', 'src/ipc.c', 'src/ime.c', 'src/config.c', headers],
  dependencies: [wayland, dependency('wlroots-0.19', 'wlroots-0.20'), dependency('pixman-1'), dependency('xkbcommon'),
    dependency('libinput'), dependency('xcb'), cc.find_library('m')],
  export_dynamic: true, install: true) # so that a crash is logged with names

# The moving background is a program of its own, so it can never stop the desktop.
sky_files = []
foreach file : [
  xml / 'stable/viewporter/viewporter.xml',
  xml / 'stable/xdg-shell/xdg-shell.xml',
  'protocols/wlr-layer-shell-unstable-v1.xml',
]
  sky_files += custom_target(input: file, output: '@BASENAME@-client.h',
    command: [scanner, 'client-header', '@INPUT@', '@OUTPUT@'])
  sky_files += custom_target(input: file, output: '@BASENAME@-code.c',
    command: [scanner, 'private-code', '@INPUT@', '@OUTPUT@'])
endforeach

executable('vapor-sky', ['sky/sky.c', sky_files],
  dependencies: [dependency('wayland-client'), dependency('wayland-egl'), dependency('egl'),
    dependency('glesv2'), cc.find_library('m')],
  install: true)
