"""Repair the exact SatDump b79af48 offline CLI status regression."""
from pathlib import Path
import sys

BROKEN = """      //  try
        {
            pipeline.value().run(input_file, output_file, parameters, input_level);
        }
    //    catch (std::exception &e)
        {
     //       logger->error("Fatal error running pipeline : " + std::string(e.what()));
            return 1;
        }"""
FIXED = """        try
        {
            pipeline.value().run(input_file, output_file, parameters, input_level);
        }
        catch (const std::exception &e)
        {
            logger->error("Fatal error running pipeline : " + std::string(e.what()));
            return 1;
        }"""
UNKNOWN = """    else
        logger->critical("Pipeline " + downlink_pipeline + " does not exist!");"""


def port(source: Path):
    path = source / "src-cli/offline.cpp"
    original = path.read_text()
    if original.count(BROKEN) != 1 or original.count(UNKNOWN) != 1:
        raise RuntimeError("SatDump offline CLI source differs from pinned b79af48")
    path.write_text(original.replace(BROKEN, FIXED).replace(UNKNOWN, """    else
    {
        logger->critical("Pipeline " + downlink_pipeline + " does not exist!");
        return 1;
    }"""))


if __name__ == "__main__":
    port(Path(sys.argv[1]))
