import json
import math
import subprocess


class InvalidVideo(ValueError):
    pass


def inspect_media(path):
    # Only inspect local files using the MOV/MP4 demuxer.
    result = subprocess.run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-f", "mov", "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt:stream_disposition=attached_pic:format=duration", "-of", "json", str(path)
    ], capture_output=True, timeout=25)
    try:
        info = json.loads(result.stdout)
        duration = float(info["format"]["duration"])
        stream = next(s for s in info["streams"] if s["codec_type"] == "video"
                      and not s.get("disposition", {}).get("attached_pic"))
        audio = [s["codec_name"] for s in info["streams"] if s["codec_type"] == "audio"]
        if (result.returncode or not math.isfinite(duration) or duration <= 0
                or min(stream["width"], stream["height"]) <= 0):
            raise InvalidVideo
        return duration, stream, audio
    except (StopIteration, KeyError, IndexError, ValueError, TypeError) as exc:
        raise InvalidVideo from exc


def probe(path):
    return inspect_media(path)[0]
