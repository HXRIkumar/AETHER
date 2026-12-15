"""Loopback video server with a filesystem allowlist and byte-range support."""
import csv
from collections import Counter
import errno
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import mimetypes
import re
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import urlopen
import webbrowser

from .benchmark import MODES, RUNS, read_json
from .media import DATA, ROOT, SCENES, write_json

WEB = ROOT/"web"
ASSETS = {"/": "index.html", "/style.css":"style.css", "/app.js":"app.js"}
RUN_PATH = re.compile(r"^/results/(junction|crossing|overhead)/(full|pilot)/([0-9a-f-]{16,24})/([a-z]+)\.json$")
DATA_PATH = re.compile(r"^/data/(junction|crossing|overhead)(\.mp4|\.json|\.replay\.json)$")


def catalog():
    items = []
    for key in SCENES:
        path = DATA/f"{key}.json"
        if not path.is_file() or not (DATA/f"{key}.mp4").is_file():
            continue
        scene = read_json(path)
        videos = []
        for manifest in (RUNS/key).glob("*/*/manifest.json"):
            spec = read_json(manifest)
            folder = manifest.parent
            size = folder.parent.name
            if (spec["sha256"] != scene["sha256"] or size not in ("full","pilot") or
                    not re.fullmatch("[0-9a-f-]{16,24}",folder.name)):
                continue
            modes = {m:f"/results/{key}/{size}/{folder.name}/{m}.json"
                     for m in MODES if (folder/f"{m}.json.gz").is_file()}
            if modes:
                videos.append(dict(id=folder.name,label=size,frames=spec["count"],budget=spec["budget"],
                                   threshold=spec["threshold"],
                                   modes=modes,stamp=manifest.stat().st_mtime))
        videos.sort(key=lambda x:(x["label"]=="full",len(x["modes"]),x["stamp"]),reverse=True)
        items.append(dict(id=key,name=scene["name"],dataset=scene["source"],sequence=scene["sequence"],
                          split=scene["split"],width=scene["width"],height=scene["height"],
                          source=scene["url"],fps=scene["fps"],frames=len(scene["frames"]),
                          replay=(DATA/f"{key}.replay.json").is_file(),runs=videos))
    return items


def summary(key, folder):
    spec = read_json(folder/"manifest.json")
    rows = []
    for mode in MODES:
        path = folder/f"{mode}.json.gz"
        if not path.exists():
            continue
        with gzip.open(path,"rt") as stream:
            item = json.load(stream)
        report = item["metrics"]
        rows.append(dict(scene=key, run=folder.name, frames=spec["count"], mode=mode,
                         threshold=spec["threshold"], budget=spec["budget"],
                         gpu=item["hardware"]["device"], model=item["hardware"]["model"],
                         **{name:report[name] for name in ("calls","fps","p50","p95","idf1","tp","fp",
                                                          "fn","precision","recall","peak",
                                                          "peakObserved","peakMatched","peakRssMiB")}))
    return rows


def summarize():
    output = []
    for scene in catalog():
        for run in scene["runs"]:
            if run["label"]=="full":
                folder = RUNS/scene["id"]/run["label"]/run["id"]
                output.extend(summary(scene["id"],folder))
    if output:
        RUNS.mkdir(exist_ok=True)
        write_json(RUNS/"comparison.json",output)
        stream = io.StringIO()
        writer = csv.DictWriter(stream,fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)
        temporary = RUNS/"comparison.csv.part"
        temporary.write_text(stream.getvalue())
        temporary.replace(RUNS/"comparison.csv")
    return output


def view_payload(path):
    view = path.with_name(path.name.replace(".json.gz",".view-1.json.gz"))
    if view.is_file() and view.stat().st_mtime_ns >= path.stat().st_mtime_ns:
        return view
    with gzip.open(path,"rt") as stream:
        record = json.load(stream)
    record.pop("detections",None)
    record.pop("frameMs",None)
    for step in record["steps"]:
        count = Counter()
        for a,b,*_ in step.pop("links"):
            count[a] += 1
            count[b] += 1
        step["nearby"] = dict(count)
    with tempfile.TemporaryDirectory(dir=view.parent,prefix=".view-") as tmp:
        temporary = Path(tmp) / view.name
        with gzip.open(temporary,"wt",compresslevel=3) as stream:
            json.dump(record,stream,separators=(",",":"))
        temporary.replace(view)
    return view


class Desk(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.respond(False)

    def do_GET(self):
        self.respond(True)

    def respond(self, body):
        path = urlsplit(self.path).path
        if path == "/scenes.json":
            data = json.dumps(catalog(),separators=(",",":")).encode()
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("X-Aether-Dashboard","1")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            if body:
                self.wfile.write(data)
            return
        encoding = None
        if path in ASSETS:
            file = WEB/ASSETS[path]
        elif DATA_PATH.fullmatch(path):
            file = DATA/path.rsplit("/",1)[1]
        elif (match := RUN_PATH.fullmatch(path)) and match[4] in MODES:
            key,kind,identifier,mode = match.groups()
            file = RUNS/key/kind/identifier/f"{mode}.json.gz"
            if file.is_file():
                file = view_payload(file)
            encoding = "gzip"
        else:
            self.send_error(404)
            return
        if not file.is_file():
            self.send_error(404)
            return
        size = file.stat().st_size
        start, end = 0,size-1
        partial = self.headers.get("Range") if file.suffix == ".mp4" else None
        if partial:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)",partial)
            if match and match[1]:
                start = int(match[1])
                end = min(end,int(match[2])) if match[2] else end
            elif match and match[2]:
                start = max(0,size-int(match[2]))
            if not match or not any(match.groups()) or not 0 <= start <= end < size:
                self.send_response(416)
                self.send_header("Content-Range",f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type",mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.send_header("Content-Length",str(end-start+1))
        if encoding:
            self.send_header("Content-Encoding",encoding)
        if file.suffix == ".mp4":
            self.send_header("Accept-Ranges","bytes")
        if partial:
            self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        if body:
            try:
                with file.open("rb") as stream:
                    stream.seek(start)
                    remaining = end-start+1
                    while remaining:
                        data = stream.read(min(remaining,256*1024))
                        if not data:
                            break
                        self.wfile.write(data)
                        remaining -= len(data)
            except (BrokenPipeError,ConnectionResetError):
                pass

    def log_message(self, fmt, *args):
        if len(args)>1 and str(args[1]).startswith(("4","5")) and self.path!="/favicon.ico":
            super().log_message(fmt,*args)


def serve(port, open_browser=False):
    try:
        server = ThreadingHTTPServer(("127.0.0.1",port),Desk)
    except OSError as exc:
        if not open_browser or exc.errno != errno.EADDRINUSE:
            raise
        address = f"http://127.0.0.1:{port}"
        with urlopen(address+"/scenes.json",timeout=2) as reply:
            if reply.headers.get("X-Aether-Dashboard") != "1":
                raise RuntimeError(f"Port {port} is already used by another app") from exc
        webbrowser.open(address)
        return
    with server:
        address = f"http://127.0.0.1:{server.server_port}"
        print(f"AETHER is ready at {address}",flush=True)
        if open_browser:
            threading.Timer(.3,webbrowser.open,args=(address,)).start()
        server.serve_forever()
