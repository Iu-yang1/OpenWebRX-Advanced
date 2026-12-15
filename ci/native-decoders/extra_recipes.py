"""Debian recipes for pinned projects without Debian packaging."""
from pathlib import Path
import shutil

def prepare_extra_recipe(name, source: Path):
    if name == "mbelib-neo":
        shutil.copytree(Path(__file__).resolve().parent / "mbelib-neo-debian", source / "debian")
        return
    if name == "openwebrx-freedv-rx":
        prepare_freedv_recipe(source)
        return
    if name not in ("sonde-decoders", "dxlaprs-lora"):
        return
    deb = source / "debian"
    deb.mkdir(exist_ok=False)
    (deb / "source").mkdir()
    (deb / "source/format").write_text("3.0 (native)\n")
    (deb / "control").write_text(
        f"Source: {name}\nSection: hamradio\nPriority: optional\n"
        "Maintainer: OpenWebRX-Advanced <Iu-yang1@users.noreply.github.com>\n"
        "Build-Depends: debhelper-compat (= 13), build-essential\n"
        "Standards-Version: 4.6.2\nRules-Requires-Root: no\n\n"
        f"Package: {name}\nArchitecture: any\n"
        "Depends: ${shlibs:Depends}, ${misc:Depends}\n"
        f"Description: {name} streaming receiver binaries for OpenWebRX\n"
    )
    (deb / "changelog").write_text(
        f"{name} (1.0) resolute; urgency=medium\n\n"
        "  * Package pinned upstream receiver binaries.\n\n"
        " -- OpenWebRX-Advanced <Iu-yang1@users.noreply.github.com>  Sun, 13 Dec 2026 14:45:00 +0000\n"
    )
    if name == "sonde-decoders":
        targets = "rs41mod dfm09mod mts01mod m10mod m20mod"
        build = f"$(MAKE) -C demod/mod CFLAGS='-O3 -std=gnu17' {targets}"
        install = f"for bin in {targets}; do install -D -m 755 demod/mod/$$bin debian/{name}/usr/bin/$$bin; done"
        shutil.copyfile(source / "LICENSE", deb / "copyright")
    else:
        build = "$(MAKE) -C src lorarx"
        install = f"install -D -m 755 out-x86_64/lorarx debian/{name}/usr/bin/lorarx"
        shutil.copyfile(source / "Licenses/README", deb / "copyright")
    (deb / "rules").write_text("#!/usr/bin/make -f\n%:\n\tdh $@\n\n"
        f"override_dh_auto_build:\n\t{build}\n\n"
        "override_dh_auto_test:\n\ttrue\n\n"
        f"override_dh_auto_install:\n\t{install}\n\n"
        "override_dh_auto_configure:\n\ttrue\n"
        "override_dh_auto_clean:\n\ttrue\n")


def prepare_freedv_recipe(source: Path):
    # Build the upstream receiver CLI against the distribution Codec2 library.
    # Ubuntu's codec2 tools package omits this executable.
    name = "openwebrx-freedv-rx"
    deb = source / "debian"
    if deb.exists():
        shutil.rmtree(deb)
    deb.mkdir()
    (deb / "source").mkdir()
    (deb / "source/format").write_text("3.0 (native)\n")
    (deb / "control").write_text(
        f"Source: {name}\nSection: hamradio\nPriority: optional\n"
        "Maintainer: OpenWebRX-Advanced <Iu-yang1@users.noreply.github.com>\n"
        "Build-Depends: debhelper-compat (= 13), build-essential, libcodec2-dev\n"
        "Standards-Version: 4.6.2\nRules-Requires-Root: no\n\n"
        f"Package: {name}\nArchitecture: any\n"
        "Depends: ${shlibs:Depends}, ${misc:Depends}\n"
        "Description: FreeDV streaming receiver CLI for OpenWebRX\n"
    )
    (deb / "changelog").write_text(
        f"{name} (1.2.0) resolute; urgency=medium\n\n"
        "  * Build pinned upstream receiver against system Codec2.\n\n"
        " -- OpenWebRX-Advanced <Iu-yang1@users.noreply.github.com>  Sun, 13 Dec 2026 15:00:00 +0000\n"
    )
    (deb / "copyright").write_text(
        "Source: https://github.com/drowe67/codec2\n"
        "Copyright: 2014 David Rowe and Codec2 contributors\n"
        "License: LGPL-2.1\n"
        "See /usr/share/common-licenses/LGPL-2.1 and upstream source notices.\n"
    )
    (deb / "rules").write_text(
        "#!/usr/bin/make -f\n%:\n\tdh $@\n\n"
        "override_dh_auto_configure:\n\ttrue\n\n"
        "override_dh_auto_build:\n"
        "\t$(CC) -O2 -std=gnu17 -Isrc -I/usr/include/codec2 -o freedv_rx src/freedv_rx.c -lcodec2 -lm\n\n"
        "override_dh_auto_test:\n\ttrue\n\n"
        f"override_dh_auto_install:\n\tinstall -D -m 755 freedv_rx debian/{name}/usr/bin/freedv_rx\n\n"
        "override_dh_auto_clean:\n\trm -f freedv_rx\n"
    )
