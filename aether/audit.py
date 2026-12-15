"""Recompute benchmark metrics from recorded boxes and compare with the manifest."""
from pathlib import Path

import numpy as np

from .benchmark import MODES, archive_source, load_result, read_json, sha
from .media import DATA
from .metrics import evaluate


def verify(folder):
    folder = Path(folder)
    spec = read_json(folder/"manifest.json")
    if not (folder/"source.zip").is_file():
        raise ValueError("The run is missing its source archive")
    archive_source(folder,spec)
    metadata = DATA/(spec["scene"]+".json")
    if sha(metadata) != spec["labelSha"] or sha(metadata.with_suffix(".mp4")) != spec["sha256"]:
        raise ValueError("Reference data differs from the benchmark")
    scene = read_json(metadata)
    count = spec["count"]
    gt, ignore = scene["frames"][:count], scene["ignore"][:count]
    rows = {}
    for mode in MODES:
        path = folder/f"{mode}.json.gz"
        if not path.exists():
            continue
        result = load_result(path,spec,mode)
        metrics = result["metrics"]
        tracks = evaluate(gt,result["frames"],ignore)
        raw = [[d for d in frame if d[6]>=round(spec["threshold"]*1000)]
               for frame in result["detections"]]
        detection = evaluate(gt,raw,ignore,identity=False)
        if metrics["detection"] != detection or any(metrics[key]!=value for key,value in tracks.items()):
            raise ValueError(f"Scoring drift in {mode}")
        for percentile in (50,95):
            sampled = float(np.percentile(result["frameMs"],percentile))
            if abs(sampled-metrics[f"p{percentile}"])>.001:
                raise ValueError(f"Latency drift in {mode}")
        rows[mode] = metrics
        print(f"Verified {mode}: {count} frames, {metrics['calls']} calls, IDF1 {tracks['idf1']:.2%}")
    if not rows:
        raise ValueError("No completed modes found")
    return rows
