"""Command shared by the production satellite service and live RF tests."""


def live_command(mode, sample_rate, frequency, output_folder, options=None):
    command = [
        "satdump", "live", mode, str(output_folder),
        "--source", "file", "--file_path", "/dev/stdin",
        "--samplerate", str(sample_rate), "--frequency", str(frequency),
        "--baseband_type", "cf32", "--baseband_format", "cf32",
    ]
    for key, value in (options or {}).items():
        command.extend(("--" + key, str(value)))
    return command
