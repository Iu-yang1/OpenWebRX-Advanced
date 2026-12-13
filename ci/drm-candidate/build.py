#!/usr/bin/env python3
"""Pinned Rafael Dream core, minimal wwek OWRX adapter. No binary redistribution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

RAFAEL = "6a1380ac94eaae68fbb40db5e3c2d8f8eca116a6"
WWEK = "fddf0cc69d0085d864d35e43e761de76104cfb17"

def run(*args, cwd=None, **kwargs):
    print("+", *map(str,args), flush=True)
    return subprocess.run(list(map(str,args)), cwd=cwd, check=True, **kwargs)

def checkout(path, repo, sha):
    path.mkdir(parents=True, exist_ok=False)
    run("git","init",path)
    run("git","-C",path,"remote","add","origin",f"https://github.com/{repo}.git")
    run("git","-C",path,"fetch","--depth=1","origin",sha)
    run("git","-C",path,"checkout","--detach","FETCH_HEAD")
    assert run("git","-C",path,"rev-parse","HEAD",capture_output=True,text=True).stdout.strip()==sha

def replace(path, old, new):
    text=path.read_text()
    if text.count(old)!=1:
        raise RuntimeError(f"{path}: expected exactly one anchor: {old!r}")
    path.write_text(text.replace(old,new,1))

def adapt(source, adapter):
    # Keep upstream stdio and receiver DSP; migrate only the socket contract.
    for name in ("StatusBroadcast.cpp","StatusBroadcast.h"):
        shutil.copy2(adapter/"src/util"/name,source/"src/util"/name)
    h=source/"src/util/StatusBroadcast.h"
    c=source/"src/util/StatusBroadcast.cpp"
    replace(h,"#include <atomic>","#include <atomic>\n#include <map>\n#include <chrono>")
    replace(h,"    void Stop();","    void Stop();\n    void Poll();")
    replace(h,"    std::thread             broadcastThread;",
        "    std::chrono::steady_clock::time_point nextBroadcast{};")
    replace(c,"    broadcastThread = std::thread(&CStatusBroadcast::BroadcastLoop, this);",
        "    nextBroadcast = std::chrono::steady_clock::now();")
    replace(c,"    if (broadcastThread.joinable())\n        broadcastThread.join();","    // Called on receiver thread; no worker to join.")
    # Same-thread snapshots avoid races with Parameter and MOT objects.
    start=c.read_text()
    a=start.index("void CStatusBroadcast::BroadcastLoop()")
    b=start.index("void CStatusBroadcast::AcceptNewClients()",a)
    c.write_text(start[:a]+'''void CStatusBroadcast::Poll()
{
#ifndef _WIN32
    if (!bRunning) return;
    const auto now = std::chrono::steady_clock::now();
    if (now < nextBroadcast) return;
    nextBroadcast = now + std::chrono::milliseconds(UPDATE_INTERVAL_MS);
    AcceptNewClients();
    if (!vecClientFds.empty()) BroadcastToClients(CollectStatusJSON());
#endif
}

'''+start[b:])
    replace(h,"    void BroadcastLoop();","    // Status is polled from the receiver loop.")
    # Never leave a truncated JSON record on a stream socket.
    replace(c,"        if (sent < 0)\n        {\n            // Client disconnected or error",
        "        if (sent < 0 || size_t(sent) != len)\n        {\n            // A slow client reconnects rather than receiving malformed JSON.")
    replace(c,"        unlink(strSocketPath.c_str());\n    }\n\n    // Create Unix Domain Socket",
        "        if (!S_ISSOCK(st.st_mode)) return false;\n        unlink(strSocketPath.c_str());\n    }\n\n    // Create Unix Domain Socket")
    replace(c,"    // Remove old socket file if exists (previous unclean exit)",
        "    if (strSocketPath.size() >= sizeof(sockaddr_un{}.sun_path)) return false;\n    // Remove old socket file if exists (previous unclean exit)")
    settings=source/"src/util/Settings.cpp"
    replace(settings,"\t\t/* Help (usage) flag ------------------------------------------------ */",
        '\t\tif (GetStringArgument(argc, argv, i, "--status-socket", "--status-socket", strArgument)) {\n'
        '\t\t\tPut("command", "status-socket", strArgument);\n\t\t\tcontinue;\n\t\t}\n\n'
        '\t\t/* Help (usage) flag ------------------------------------------------ */')
    replace(settings,'\t\t"  -I <s>, --snddevin <s>       set sound in device\\n"',
        '\t\t"  --status-socket <s>          Unix domain status socket\\n"\n'
        '\t\t"  -I <s>, --snddevin <s>       set sound in device\\n"')
    main=source/"src/main.cpp"
    replace(main,'#include "util/Settings.h"','#include "util/Settings.h"\n#include "util/StatusBroadcast.h"')
    replace(main,"#endif\n        ERunState eRunState = RESTART;",
        '''#endif
        CStatusBroadcast owrxStatus;
        const string path = Settings.Get("command", "status-socket", string());
        if (!path.empty() && !owrxStatus.Start(&DRMReceiver, path)) {
            cerr << "Cannot open requested DRM status socket" << endl;
            return 1;
        }
        ERunState eRunState = RESTART;''')
    replace(main,"            DRMReceiver.process();","            DRMReceiver.process();\n            owrxStatus.Poll();")
    replace(main,"        DRMReceiver.CloseSoundInterfaces();","        owrxStatus.Stop();\n        DRMReceiver.CloseSoundInterfaces();")
    with (source/"dream.pro").open("a") as f:
        f.write("\n# OpenWebRX console status adapter, upstream DSP stays intact.\n"
                "console:unix {\n    SOURCES += src/util/StatusBroadcast.cpp\n"
                "    HEADERS += src/util/StatusBroadcast.h\n}\n")
    # The previous station failure was a real FDK buffer contract violation.
    # Keep the minimal validated capacity fix, without reintroducing our
    # separate superframe/reverb implementation.
    codec=source/"src/sourcedecoders/fdk_aac_codec.cpp"
    replace(codec,"    size_t output_size = unsigned(pinfo->frameSize * pinfo->numChannels);\n"
        "    if(sizeof (decode_buf) < sizeof(int16_t)*output_size) {\n"
        '        cerr << "can\'t fit output into decoder buffer" << endl;\n'
        "        return CAudioCodec::DECODER_ERROR_UNKNOWN;\n    }\n\n"
        "    memset(decode_buf, 0, sizeof(int16_t)*output_size);\n"
        "    err = aacDecoder_DecodeFrame(hDecoder, decode_buf, int(output_size), 0);",
        "    const size_t capacity = sizeof(decode_buf) / sizeof(decode_buf[0]);\n"
        "    memset(decode_buf, 0, sizeof(decode_buf));\n"
        "    err = aacDecoder_DecodeFrame(hDecoder, decode_buf, int(capacity), 0);\n"
        "    pinfo = aacDecoder_GetStreamInfo(hDecoder);\n"
        "    if (err == AAC_DEC_OK && (!pinfo || pinfo->frameSize <= 0 || pinfo->numChannels <= 0 ||\n"
        "        pinfo->numChannels > 2 || size_t(pinfo->frameSize) > capacity / size_t(pinfo->numChannels)))\n"
        "        return CAudioCodec::DECODER_ERROR_UNKNOWN;\n"
        "    const size_t output_size = err == AAC_DEC_OK ? size_t(pinfo->frameSize) * size_t(pinfo->numChannels) : 0;")
    # Upstream vendored FDK is deliberately built locally, not installed globally.

def main():
    p=argparse.ArgumentParser()
    p.add_argument("work",type=Path)
    p.add_argument("--jobs",type=int,default=2)
    args=p.parse_args()
    work=args.work.resolve()
    work.mkdir(parents=True,exist_ok=False)
    source,adapter=work/"rafael",work/"wwek"
    checkout(source,"rafael2k/dream",RAFAEL)
    checkout(adapter,"wwek/dream",WWEK)
    adapt(source,adapter)
    run("git","-C",source,"diff","--check")
    # Preserve patch provenance including the added status adapter files.
    run("git","-C",source,"add","-N","src/util/StatusBroadcast.cpp","src/util/StatusBroadcast.h")
    with (work/"openwebrx-port.diff").open("w") as out:
        run("git","-C",source,"diff",stdout=out)
    build=work/"build"
    build.mkdir()
    run("qmake",source/"dream.pro","CONFIG+=console","CONFIG+=vendored-fdk",cwd=build)
    run("make",f"-j{args.jobs}",cwd=build)
    binary=build/"dream"
    assert binary.is_file()
    linkage=run("ldd",binary,capture_output=True,text=True).stdout
    print(linkage)
    assert "not found" not in linkage and "libfdk-aac.so" not in linkage, linkage
    helptext=run(binary,"--help",capture_output=True,text=True)
    help_output=helptext.stdout+helptext.stderr
    for opt in ("--status-socket","--sigsrate","--audsrate","--snddevin","--snddevout"):
        assert opt in help_output,opt
    tests=work/"tests"
    tests.mkdir()
    # Share the exact upstream vendored static FDK build with upstream tests.
    (tests/"fdk-aac-build").symlink_to(build/"fdk-aac-build",target_is_directory=True)
    run("qmake",source/"DreamTests/XheAacTests.pro",cwd=tests)
    run("make",f"-j{args.jobs}",cwd=tests)
    with (work/"upstream-xhe-tests.log").open("w") as log:
        run(tests/"tst_xheaac", "-o","-,txt",cwd=tests,stdout=log,stderr=subprocess.STDOUT)
    result=(work/"upstream-xhe-tests.log").read_text()
    print(result)
    assert "0 failed" in result and "0 skipped" in result
    for name in ("encodeDecode","encodeDecodeLowRate","corruptedSuperFrames"):
        assert f"PASS   : XheAacTest::{name}()" in result,name
    (work/"build-report.json").write_text(json.dumps({
        "core":RAFAEL,"adapter":WWEK,"binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
        "upstream_xhe_tests":"passed","linked_fdk":"vendored static","station":"not tested"
    },indent=2)+"\n")
    print("Candidate built locally:",binary)
if __name__=="__main__":
    main()
