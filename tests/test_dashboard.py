"""Exercise the local dashboard with the installed Chrome."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from aether.dashboard import Desk, catalog
from aether.media import ROOT

CHROME = Path("/Applications/Google Chrome.app")
SCREENSHOTS = ROOT/"runs"/"screenshots"


@unittest.skipUnless(CHROME.exists() and catalog(),"Chrome and local footage are required")
class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),Desk)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f"http://127.0.0.1:{cls.server.server_port}"
        cls.runtime=sync_playwright().start()
        cls.browser=cls.runtime.chromium.launch(channel="chrome",headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.runtime.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def page(self, width=1440, height=900, dpi=1):
        page=self.browser.new_page(viewport={"width":width,"height":height},
                                   device_scale_factor=dpi, reduced_motion="reduce")
        self.addCleanup(page.close)
        page.goto(self.url,wait_until="networkidle")
        page.wait_for_function("document.querySelector('video').readyState>=2")
        return page

    def seek(self,page,frame):
        found=page.locator("#seek")
        found.evaluate("(el,n)=>{el.value=n;el.dispatchEvent(new Event('input'))}",frame)
        page.wait_for_function("(n)=>document.querySelector('#seek').getAttribute('aria-valuetext') === 'Frame '+(n+1)",arg=frame)

    def test_transport_selection_and_layout(self):
        from playwright.sync_api import expect
        page=self.page(dpi=2)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.locator("#run").select_option("replay")
        expect(page.locator("#status")).to_have_text("Annotation replay")
        page.wait_for_function("document.querySelector('video').readyState>=2")
        self.seek(page,40)
        page.get_by_label("Next frame").click()
        expect(page.locator("#frame-id")).to_contain_text("Frame 42 ")
        page.get_by_label("Previous frame").click()
        expect(page.locator("#frame-id")).to_contain_text("Frame 41 ")
        page.locator("#play").click()
        page.wait_for_function("Number(document.querySelector('#seek').value)>42")
        page.locator("#play").click()
        expect(page.locator("#play")).to_have_attribute("aria-label","Play")
        self.seek(page,15)
        page.locator("#tiles").click()
        expect(page.locator("#tiles")).to_have_attribute("aria-pressed","true")
        page.locator("#heat").click()
        page.locator("#heat").click()
        page.locator("#tile-map button").nth(2).click()
        expect(page.locator("#tile-detail")).to_contain_text("Region 3")
        option=page.locator("#track-select option").nth(1).get_attribute("value")
        page.locator("#track-select").select_option(option)
        expect(page.locator("#track-detail")).to_contain_text("#"+option)
        page.locator("#gap").click()
        page.wait_for_function("document.querySelector('#video').seeking===false")
        page.locator("#peak").click()
        page.wait_for_function("document.querySelector('#video').seeking===false")
        self.assertTrue(page.locator("#overlay").evaluate("el => el.width === Math.round(el.clientWidth * devicePixelRatio)"))
        self.assertEqual(errors,[])
        SCREENSHOTS.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=SCREENSHOTS/"desktop-replay.png",full_page=True)
        for width,height in ((1280,800),(390,844)):
            page.set_viewport_size({"width":width,"height":height})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            page.screenshot(path=SCREENSHOTS/f"replay-{width}.png",full_page=True)
        for key in ("crossing","overhead","junction"):
            page.locator("#scene").select_option(key)
            expect(page.locator("#scene-source")).to_contain_text(
                next(s["sequence"] for s in catalog() if s["id"]==key))
            page.wait_for_function("document.querySelector('video').readyState>=2")
        self.assertEqual(errors,[])

    def test_comparison_shared_clock_and_export(self):
        from playwright.sync_api import expect
        run=next((r for r in catalog()[0]["runs"] if {"fixed","adaptive"}<=r["modes"].keys()),None)
        if run is None:
            self.skipTest("At least one paired GPU result is required")
        page=self.page()
        page.locator("#run").select_option(run["id"])
        page.locator("#mode").select_option("compare")
        expect(page.locator("#view-left")).to_have_text("Fixed tiles")
        expect(page.locator("#view-right")).to_have_text("Adaptive tiles")
        self.assertEqual(page.locator("video").count(),1)
        self.seek(page,min(10,run["frames"]-1))
        page.locator("#divider").focus()
        page.keyboard.press("ArrowRight")
        expect(page.locator("#split")).to_have_attribute("style","left: 51%;")
        prev=page.locator("#frame-id").inner_text()
        page.locator("#tiles").click()
        expect(page.locator("#frame-id")).to_have_text(prev)
        with page.expect_download() as received:
            page.locator("#export").click()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"test.json"
            received.value.save_as(path)
            data=json.loads(path.read_text())
        self.assertTrue({"fixed","adaptive"}<={r["mode"] for r in data})
        self.assertTrue(all(r["run"]==run["id"] for r in data))
        SCREENSHOTS.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=SCREENSHOTS/"compare.png",full_page=True)

    def test_failed_run_and_range_requests(self):
        from playwright.sync_api import expect
        req=Request(self.url+"/data/junction.mp4",headers={"Range":"bytes=0-31"})
        with urlopen(req) as response:
            self.assertEqual(response.status,206)
            self.assertEqual(len(response.read()),32)
            self.assertTrue(response.headers["Content-Range"].startswith("bytes 0-31/"))
        with self.assertRaises(HTTPError) as missing:
            urlopen(self.url+"/data/../.git/config")
        self.assertEqual(missing.exception.code,404)
        page=self.browser.new_page()
        self.addCleanup(page.close)
        page.route("**/data/*.json",lambda route:route.fulfill(status=503,body="unavailable"))
        page.goto(self.url,wait_until="networkidle")
        expect(page.get_by_role("alert")).to_contain_text("503")
        expect(page.locator("#status")).to_have_text("Scene unavailable")

    def test_missing_clips_has_recovery_instructions(self):
        from playwright.sync_api import expect
        page=self.browser.new_page()
        self.addCleanup(page.close)
        page.route("**/scenes.json",lambda route:route.fulfill(json=[]))
        page.goto(self.url,wait_until="networkidle")
        expect(page.get_by_role("alert")).to_contain_text("aether prepare")
        expect(page.locator("#desk")).to_be_hidden()

    def test_link_opens_requested_source_and_frame(self):
        from playwright.sync_api import expect
        page=self.browser.new_page()
        self.addCleanup(page.close)
        page.goto(self.url+"/?scene=crossing&view=reference&frame=202",wait_until="networkidle")
        expect(page.locator("#scene-title")).to_have_text("Cycle crossing")
        expect(page.locator("#mode")).to_have_value("reference")
        expect(page.locator("#frame-id")).to_contain_text("Frame 202 ")
