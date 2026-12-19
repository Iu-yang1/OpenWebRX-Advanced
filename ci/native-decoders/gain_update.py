"""Build the native gain update against pinned CSDR in both release containers."""
from build import DIST, LOCK, ROOT, WORK, build_extensions, checkout, port_csdr_exec, run


def main():
    DIST.mkdir()
    _, csdr = checkout(next(item for item in LOCK["core"] if item[0] == "csdr"))
    port_csdr_exec(csdr)
    run("cmake", "-S", csdr, "-B", csdr / "build", "-DCMAKE_BUILD_TYPE=Release")
    run("cmake", "--build", csdr / "build", "-j2")
    run("cmake", "--install", csdr / "build")
    run("ldconfig")
    build_extensions(ROOT, WORK, DIST, LOCK, checkout, run, install=False)


if __name__ == "__main__":
    main()
