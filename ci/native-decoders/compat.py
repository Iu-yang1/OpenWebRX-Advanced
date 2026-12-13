"""Source adaptations for Boost.Asio 1.90 in the pinned dump978 tree."""
from pathlib import Path


def replace_required(path, before, after):
    content = path.read_text()
    if before not in content:
        raise ValueError(f"{path.name}: upstream compatibility anchor missing: {before}")
    path.write_text(content.replace(before, after))


def insert_asio_include(content):
    """Keep feature-test macros and header guards ahead of system headers."""
    lines = content.splitlines(keepends=True)
    first_include = next(i for i, line in enumerate(lines) if line.lstrip().startswith("#include "))
    lines.insert(first_include, "#include <boost/asio.hpp>\n")
    return "".join(lines)


def port_dump978(source: Path):
    # glibc requires feature-test macros before the first system header.
    # _BSD_SOURCE is obsolete; _DEFAULT_SOURCE retains termios hardware flow control.
    replace_required(source / "stratux_serial.cc",
        "#define _DEFAULT_SOURCE\n#define _BSD_SOURCE",
        "#ifndef _DEFAULT_SOURCE\n#define _DEFAULT_SOURCE 1\n#endif")
    # The old io_service typedef and resolver query API were removed in Asio.
    # Preserve the original event-loop and strand semantics.
    for path in sorted([*source.glob("*.h"), *source.glob("*.cc")]):
        content = path.read_text()
        new = content.replace("boost/asio/io_service.hpp", "boost/asio/io_context.hpp")
        new = new.replace("asio::io_service::strand", "asio::strand<boost::asio::io_context::executor_type>")
        new = new.replace("asio::io_service", "asio::io_context")
        new = new.replace("strand_(service)", "strand_(boost::asio::make_strand(service))")
        new = new.replace("strand_.wrap(", "boost::asio::bind_executor(strand_, ")
        new = new.replace("strand_.dispatch(", "boost::asio::dispatch(strand_, ")
        new = new.replace("service_.post(", "boost::asio::post(service_, ")
        new = new.replace(".expires_from_now(", ".expires_after(")
        if new != content:
            # Add declarations explicitly rather than relying on transitive headers.
            new = insert_asio_include(new)
            path.write_text(new)

    # Keep the resolver results alive for the complete asynchronous retry chain.
    replace_required(source / "socket_input.h",
        "boost::asio::ip::tcp::resolver::iterator next_endpoint_;",
        "boost::asio::ip::tcp::resolver::results_type endpoints_;\n"
        "        boost::asio::ip::tcp::resolver::results_type::const_iterator next_endpoint_;")
    replace_required(source / "socket_input.cc",
        "    tcp::resolver::query query(host_, port_or_service_);\n"
        "    resolver_.async_resolve(query, [this, self](const boost::system::error_code &ec, tcp::resolver::iterator it) {",
        "    resolver_.async_resolve(host_, port_or_service_, [this, self](const boost::system::error_code &ec, tcp::resolver::results_type results) {")
    replace_required(source / "socket_input.cc", "next_endpoint_ = it;",
        "endpoints_ = std::move(results);\n            next_endpoint_ = endpoints_.begin();")
    replace_required(source / "socket_input.cc", "next_endpoint_ == tcp::resolver::iterator()",
        "next_endpoint_ == endpoints_.end()")
    replace_required(source / "socket_input.cc", "tcp::endpoint endpoint = *next_endpoint_++;",
        "tcp::endpoint endpoint = (next_endpoint_++)->endpoint();")
    replace_required(source / "dump978_main.cc",
        "            tcp::resolver::query query(l.host, l.port, tcp::resolver::query::passive);\n"
        "            boost::system::error_code ec;\n\n"
        "            bool success = false;\n"
        "            tcp::resolver::iterator end;\n"
        "            for (auto i = resolver.resolve(query, ec); i != end; ++i) {\n"
        "                const auto &endpoint = i->endpoint();",
        "            boost::system::error_code ec;\n"
        "            auto endpoints = resolver.resolve(l.host, l.port, tcp::resolver::passive, ec);\n\n"
        "            bool success = false;\n"
        "            for (const auto &entry : endpoints) {\n"
        "                const auto endpoint = entry.endpoint();")
    # Asio and Boost.System no longer need a separately linked libboost_system.
    replace_required(source / "Makefile", "-std=c++11", "-std=c++17")
    replace_required(source / "Makefile", "-lboost_system ", "")


def port_dump1090(source: Path):
    # Preserve the spinner behavior and the exact allocation size, with GCC
    # warnings still treated as errors.
    replace_required(source / "interactive.c", "char spinner[4]", "char spinner[5]")
    replace_required(source / "net_io.c", "calloc(sizeof(*service), 1)",
                     "calloc(1, sizeof(*service))")
    # Both definition and external declaration must agree. The existing 64
    # six-bit code points remain unchanged; the extra byte is the terminator.
    replace_required(source / "ais_charset.c", "char ais_charset[64]", "char ais_charset[65]")
    replace_required(source / "ais_charset.h", "extern char ais_charset[64]", "extern char ais_charset[65]")
    # Also fix the next transposed allocation before GCC reaches adaptive.c.
    replace_required(source / "adaptive.c", "calloc(sizeof(unsigned), 65536)",
                     "calloc(65536, sizeof(unsigned))")


def port_digiham(source: Path):
    path = source / "src/mbe_synthesizer/mbe_synthesizer.cpp"
    # The Unix overload ignored its path argument and connected to a fixed
    # pathname. Honor the configured endpoint, including the existing default.
    replace_required(path,
        '    const char* socket_path = "/tmp/codecserver.sock";\n'
        '    strncpy(addr.sun_path, socket_path, strlen(socket_path));',
        '    if (path.empty() || path.size() >= sizeof(addr.sun_path)) {\n'
        '        throw ConnectionError("invalid Unix socket path");\n'
        '    }\n'
        '    std::memcpy(addr.sun_path, path.c_str(), path.size() + 1);')
    # Preserve errno across close and release the fd on failed connects.
    replace_required(path,
        '        throw ConnectionError("connection failure: " + std::string(strerror(errno)));',
        '        const int error = errno;\n'
        '        ::close(sock);\n'
        '        throw ConnectionError("connection failure: " + std::string(strerror(error)));')
    # The temporary string returned by ss.str() expired before getaddrinfo.
    replace_required(path, '    const char* service = ss.str().c_str();',
                     '    const std::string service = ss.str();')
    replace_required(path, 'getaddrinfo(host.c_str(), service, &hints, &result)',
                     'getaddrinfo(host.c_str(), service.c_str(), &hints, &result)')
