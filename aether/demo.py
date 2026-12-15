"""Record a private walkthrough of real dashboard footage and its measured comparison."""
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

from .dashboard import Desk, RUNS, catalog, view_payload
from .media import ROOT, ffmpeg


def predicted_example(frames):
    candidates = []
    for index in range(30,min(120,len(frames)-20)):
        following = {row[0]:row for row in frames[index+1]}
        for row in frames[index]:
            after = following.get(row[0])
            if row[7]==0 and after and after[7] and row[4]>=45 and row[5]>=35:
                candidates.append((row[4]*row[5],index,row[0]))
    if not candidates:
        raise ValueError("No visible observation-to-prediction transition in the selected run")
    _, index, identifier = max(candidates)
    return index, identifier


def record():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH",str(ROOT/".aether/playwright"))
    from playwright.sync_api import sync_playwright
    scene = next((s for s in catalog() if any(
        r["label"]=="full" and {"fixed","adaptive"}<=r["modes"].keys() for r in s["runs"])),None)
    if not scene:
        raise ValueError("Complete paired fixed and adaptive benchmarks before recording")
    run = next(r for r in scene["runs"] if r["label"]=="full" and {"fixed","adaptive"}<=r["modes"].keys())
    frames = run["frames"]
    source_result = RUNS/scene["id"]/run["label"]/run["id"]/"adaptive.json.gz"
    with gzip.open(source_result,"rt") as equipped:
        example, track = predicted_example(json.load(equipped)["frames"])
    for mode in run["modes"]:
        view_payload(source_result.with_name(mode+".json.gz"))
    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1",0),Desk) as server:
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="chrome",headless=True)
                context = browser.new_context(viewport={"width":1280,"height":800},
                                              record_video_dir=temp,
                                              record_video_size={"width":1280,"height":800})
                start = time.monotonic()
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/",wait_until="networkidle")
                if page.locator("#scene").input_value()!=scene["id"]:
                    page.locator("#scene").select_option(scene["id"])
                if page.locator("#run").input_value()!=run["id"]:
                    page.locator("#run").select_option(run["id"])
                page.wait_for_function("document.querySelector('video').readyState>=2")
                page.add_style_tag(content="""
                    .stage { max-height:430px }
                    #walkthrough {
                        position:fixed;z-index:10;left:50%;top:8px;margin:0;
                        transform:translateX(-50%);white-space:nowrap;
                        padding:7px 12px;background:#0c1c27f5;color:#f5fbff;
                        font:600 14px/1.4 system-ui;border:1px solid #55828b;
                        border-radius:7px;box-shadow:0 3px 16px #0006
                    }""")

                def caption(text):
                    page.evaluate("""text => {
                        let el=document.getElementById("walkthrough");
                        if (!el) {
                            el=document.createElement("p");
                            el.id="walkthrough"; document.body.append(el);
                        }
                        el.textContent=text;
                    }""",text)

                def seek(frame):
                    page.locator("#seek").evaluate(
                        "(el,n)=>{el.value=n;el.dispatchEvent(new Event('input'))}",frame)
                    page.wait_for_function("(n)=>Number(document.querySelector('#seek').value)===n",arg=frame)

                seek(0)
                caption("AETHER  /  Tracking a crowded junction")
                trim = max(0,time.monotonic()-start-.15)
                page.locator("#speed").select_option(".5")
                page.locator("#play").click()
                page.wait_for_timeout(6500)
                page.locator("#play").click()
                seek(example)
                page.locator("#track-select").select_option(str(track))
                caption("Track #"+str(track)+" has a detector observation on this frame")
                page.wait_for_timeout(2200)
                seek(example+1)
                caption("The predicted position keeps the same ID through a skipped observation")
                page.wait_for_timeout(3800)
                page.locator("#tiles").click()
                caption("Two priority regions each frame, with periodic full scans")
                page.locator("#play").click()
                page.wait_for_timeout(5800)
                page.locator("#play").click()
                page.locator("#mode").select_option("compare")
                seek(min(10,frames-1))
                caption("Fixed tiling and adaptive tiling, on a single playhead")
                for value in (45,39,34,29,34,41,50,59,66,73,62,50):
                    page.locator("#divider").evaluate(
                        "(el,value)=>{el.value=value;el.dispatchEvent(new Event('input'))}",value)
                    page.wait_for_timeout(450)
                page.locator("#mode").select_option("adaptive")
                page.locator("#miss").click()
                caption("Review a frame where a labeled object was missed")
                page.wait_for_timeout(4800)
                page.locator("#benchmark").scroll_into_view_if_needed()
                caption("Measured on a Tesla T4  /  "+page.locator("#takeaway").inner_text())
                page.wait_for_timeout(4000)
                endcard = Path(temp)/"scorecard.png"
                page.add_style_tag(content="""
                    .intro,.desk,footer,#walkthrough{display:none!important}
                    main{padding-top:78px;width:1120px;margin:auto}
                    .benchmark{margin-top:12px}
                    #benchmark-title{font-size:21px}
                    .benchmark-head{padding:18px}
                    .benchmark th,.benchmark td{font-size:14px;padding:14px 16px}
                    #takeaway{padding:17px;font-size:16px;color:#6ee2df}
                    #reading{display:none}
                    #end-title{font-size:43px;font-weight:650;letter-spacing:-.04em}
                    #end-subtitle{font-size:14px;color:#a0b2c1;margin:5px 0 20px}
                """)
                page.evaluate("""() => {
                    const main = document.querySelector("main");
                    const title = document.createElement("p");
                    const subtitle = document.createElement("p");
                    title.id = "end-title";
                    subtitle.id = "end-subtitle";
                    title.textContent = "What the scheduler saved";
                    subtitle.textContent = document.querySelector("#scene-title").textContent +
                        " · " + document.querySelector("#scene-source").textContent;
                    main.prepend(title,subtitle);
                    window.scrollTo(0,0);
                }""")
                page.screenshot(path=endcard)
                recording = page.video
                context.close()
                browser.close()
                source = recording.path()
            output = RUNS/"AETHER-private-demo.mp4"
            encoded = Path(temp)/"demo.mp4"
            subprocess.run([ffmpeg(),"-hide_banner","-loglevel","error","-y",
                            "-ss",str(trim),"-t","31","-i",str(source),
                            "-loop","1","-framerate","25","-t","7","-i",str(endcard),
                            "-filter_complex",
                            "[0:v]crop=1280:704:0:0,pad=1280:720:0:0:color=0x090f14,setsar=1[a];"
                            "[1:v]crop=1280:720:0:0,setsar=1[b];[a][b]concat=n=2:v=1:a=0,format=yuv420p",
                            "-c:v","libx264",
                            "-preset","fast","-crf","20","-movflags","+faststart",str(encoded)],check=True)
            encoded.replace(output)
            print(f"Recorded {output}",flush=True)
        finally:
            server.shutdown()
            thread.join()
    return output
