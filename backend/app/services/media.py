import json
import math
import subprocess


class InvalidVideo(ValueError):
    pass


def probe(path):
    # Only inspect local files using the MOV/MP4 demuxer.
    result = subprocess.run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-f", "mov", "-select_streams", "V:0", "-show_entries",
        "stream=width,height:format=duration", "-of", "json", str(path)
    ], capture_output=True, timeout=25)
    try:
        info = json.loads(result.stdout)
        duration = float(info["format"]["duration"])
        stream = info["streams"][0]
        if (result.returncode or not math.isfinite(duration) or duration <= 0
                or min(stream["width"], stream["height"]) <= 0):
            raise InvalidVideo
        return duration
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise InvalidVideo from exc
