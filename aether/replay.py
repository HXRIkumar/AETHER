"""Evaluate missing observations on a laptop with no detector or GPU installed."""
import json
import subprocess
import numpy as np

from .media import DATA, digest, ffmpeg, write_json
from .motion import SIZE
from .pipeline import process


def thumbnails(video):
    w,h = SIZE
    args = [ffmpeg(), "-nostdin", "-loglevel", "error", "-threads", "2", "-i", str(video),
            "-filter_threads", "1", "-vf", f"scale={w}:{h}:flags=area,format=gray",
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as stream:
        while True:
            frame = stream.stdout.read(w*h)
            if not frame:
                break
            yield np.frombuffer(frame,dtype=np.uint8).reshape(h,w)
        if stream.wait():
            raise ValueError("Video preview decode failed")


def replay(key, budget=2):
    video = DATA / (key + ".mp4")
    scene = json.loads((DATA/(key+".json")).read_text())
    if digest(video.read_bytes()) != scene["sha256"]:
        raise ValueError("Video does not match annotations")
    stream = thumbnails(video)
    report = process(scene,"adaptive",budget,len(scene["frames"]), previews=stream)
    if next(stream, None) is not None:
        raise ValueError("Video is longer than its labels")
    report.update(sha256=scene["sha256"], source="Supplied boxes with IDs withheld")
    write_json(DATA/(key+".replay.json"),report)
    print(key,"tracker replay",report["metrics"],flush=True)
    return report
