"""Targeted fixes to the pinned CSDR external-process bridge."""
from pathlib import Path
from agc_native import port_csdr as port_native_agc

def replace(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise RuntimeError(f"{path}: expected one anchor: {old!r}")
    path.write_text(text.replace(old, new, 1))

def port(source: Path):
    port_native_agc(source, replace)
    cpp = source / "src/lib/exec.cpp"
    h = source / "include/exec.hpp"
    replace(h, "#include <vector>", "#include <vector>\n#include <atomic>")
    replace(h, "            bool run = true;", "            std::atomic<bool> run{true};")
    replace(h, "            bool canProcess() override;", "            bool canProcess() override;\n            void wait(std::unique_lock<std::mutex>& lock) override;")
    ringbuffer = source / "src/lib/ringbuffer.cpp"
    replace(ringbuffer, "    condition.wait(lk);", """    // A notification can arrive between available() and wait(). Bound the
    // sleep so finite streams and shutdown cannot lose their final wakeup.
    condition.wait_for(lk, std::chrono::milliseconds(100));""")
    replace(ringbuffer, '#include "ringbuffer.hpp"', '#include "ringbuffer.hpp"\n#include <chrono>')
    port_ringbuffer_mapping(ringbuffer)
    port_child_start(cpp)
    port_output_pump(cpp)
    port_child_shutdown(cpp)
    port_input_pump(cpp)


def port_ringbuffer_mapping(path):
    replace(path, """        addr = static_cast<unsigned char*>(::mremap(addr, 2 * bytes, bytes, 0));
        if (addr == MAP_FAILED) {
            continue;
        }

""", """        // Keep both halves reserved until the alias replaces our own second half.
        // Shrinking first permits another allocator to occupy the target address.
""")
    replace(path, """        if (addr2 == MAP_FAILED) {
            ::munmap(addr, bytes);
            continue;
        }""", """        if (addr2 == MAP_FAILED) {
            ::munmap(addr, 2 * bytes);
            continue;
        }""")


def port_child_start(cpp):
    replace(cpp, "    char* c_args[s];", """    if (s == 0) throw std::invalid_argument("ExecModule requires a command");
    std::vector<char*> c_args(s + 1, nullptr);""")
    replace(cpp, "execvp(c_args[0], c_args)", "execvp(c_args[0], c_args.data())")
    replace(cpp, "    pipe(readPipes);\n    int writePipes[2];\n    pipe(writePipes);", """    if (pipe2(readPipes, O_CLOEXEC) != 0)
        throw std::runtime_error("could not create child output pipe");
    int writePipes[2];
    if (pipe2(writePipes, O_CLOEXEC) != 0) {
        close(readPipes[0]); close(readPipes[1]);
        throw std::runtime_error("could not create child input pipe");
    }
    readOffset = writeOffset = 0;
    run = true;""")
    replace(cpp, "        case -1:\n            throw std::runtime_error(\"could not fork\");", """        case -1:
            close(readPipes[0]); close(readPipes[1]);
            close(writePipes[0]); close(writePipes[1]);
            child_pid = 0;
            throw std::runtime_error("could not fork");""")
    replace(cpp, "            exit(-1);", "            _exit(127);")


def port_output_pump(cpp):
    replace(cpp, "int rc = poll(&pfd, 1, 10000);", "int rc = poll(&pfd, 1, 100);")
    replace(cpp, """        if (rc == -1) {
            std::cerr << "ExecModule: poll() failed: " << strerror(errno) << "\\n";
            return;
        }
        if (pfd.revents & POLLERR)""", """        if (rc == -1) {
            if (errno == EINTR) continue;
            std::cerr << "ExecModule: poll() failed: " << strerror(errno) << "\\n";
            break;
        }
        if ((pfd.revents & (POLLHUP | POLLNVAL)) && !(pfd.revents & POLLIN)) break;
        if (pfd.revents & POLLERR)""")
    replace(cpp, """            std::lock_guard<std::mutex> lock(this->processMutex);
            available = this->writer->writeable();
            if (available == 0) {
                std::cerr << "ExecModule: writer cannot accept data. Stopping readLoop";
                run = false;
            } else {""", """            std::unique_lock<std::mutex> lock(this->processMutex);
            available = this->writer == nullptr ? 0 : this->writer->writeable();
            if (available == 0) {
                // A temporarily full/detached writer is backpressure, not EOF.
                lock.unlock();
                std::this_thread::sleep_for(std::chrono::milliseconds(2));
            } else {""")
    replace(cpp, """                    if (errno != EAGAIN) {
                        run = false;
                    }""", """                    if (read_bytes == 0 || (errno != EAGAIN && errno != EINTR)) {
                        run = false;
                    }""")
    replace(cpp, "    }\n    closePipes();\n}\n\ntemplate <typename T, typename U>\nvoid ExecModule<T, U>::closePipes()", "    }\n    run = false;\n}\n\ntemplate <typename T, typename U>\nvoid ExecModule<T, U>::closePipes()")


def port_child_shutdown(cpp):
    replace(cpp, "        // this probably has no effect\n        closePipes();", """        // Join the output pump before closing its descriptors.
        if (readThread != nullptr) {
            readThread->join();
            delete readThread;
            readThread = nullptr;
        }
        {
            std::lock_guard<std::mutex> ioLock(this->processMutex);
            closePipes();
        }""")
    replace(cpp, "            fcntl(this->writePipe, F_SETFL, fcntl(this->writePipe, F_GETFL) & ~O_NONBLOCK);\n            T toflush[flushSize] = {0};\n            write(this->writePipe, &toflush, sizeof(T) * flushSize);", """            // Preserve the best-effort flush without blocking shutdown on a full pipe.
            std::vector<T> toflush(flushSize);
            write(this->writePipe, toflush.data(), sizeof(T) * flushSize);""")
    replace(cpp, "    std::lock_guard<std::mutex> p_lock(this->processMutex);\n    std::lock_guard<std::mutex> c_lock(this->childMutex);", "    std::lock_guard<std::mutex> c_lock(this->childMutex);")


def port_input_pump(cpp):
    replace(cpp, "    if (this->child_pid == 0 || this->writePipe == -1) {", "    if (!run || this->child_pid == 0 || this->writePipe == -1) {")
    replace(cpp, "        stopChild();\n        return false;", "        // The caller holds processMutex. Shutdown is owned by stop/restart.\n        run = false;\n        return false;")
    replace(cpp, "    size_t available = this->reader->available();\n    if (available == 0) return;", "    if (!run || this->writePipe == -1) return;\n    size_t available = this->reader->available();\n    if (available == 0) return;")

    replace(cpp, """template <typename T, typename U>
void ExecModule<T, U>::process()""", """template <typename T, typename U>
void ExecModule<T, U>::wait(std::unique_lock<std::mutex>& lock) {
    // Pipe backpressure can clear without a new input-buffer notification.
    bool pending;
    {
        std::lock_guard<std::mutex> ioLock(this->processMutex);
        pending = this->reader != nullptr && this->reader->available() > 0;
    }
    if (!pending) {
        Module<T, U>::wait(lock);
        return;
    }
    lock.unlock();
    std::this_thread::sleep_for(std::chrono::milliseconds(2));
    lock.lock();
}

template <typename T, typename U>
void ExecModule<T, U>::process()""")

if __name__ == "__main__":
    import sys
    port(Path(sys.argv[1]))
