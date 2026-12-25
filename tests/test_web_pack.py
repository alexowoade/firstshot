"""Public pack and printed-brief checks."""

import functools
import http.server
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
CHROME = next(filter(None, map(shutil.which, (
    "google-chrome", "chromium", "chromium-browser", "chrome"))), None)
# Clicks the real Print button; the print dialog itself is stubbed.
CLICK_PRINT = """
window.print = () => {};
const ready = setInterval(() => {
  if (!document.querySelector("#player option")) return;
  clearInterval(ready);
  const slice = document.getElementById("slice");
  slice.value = new URLSearchParams(location.search).get("view");
  slice.dispatchEvent(new Event("change"));
  if (location.search.includes("tilt")) document.getElementById("toggle-tilt").click();
  document.getElementById("print-brief").click();
}, 20);
"""


class PublicPack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs = {}
        cls.profiles = {}
        for map_name in ("haven", "ascent"):
            pack = json.loads((WEB / "public" / f"{map_name}_pack.json")
                              .read_text(encoding="utf-8"))
            cls.packs[map_name] = pack
            cls.profiles[f"{map_name}:baseline"] = pack["baseline"]
            for group in ("by_circuit", "by_side", "by_armor",
                          "by_agent", "players"):
                for name, profile in pack[group].items():
                    cls.profiles[f"{map_name}:{group}:{name}"] = profile

    def test_both_maps_present_with_agent_slice(self):
        for map_name, pack in self.packs.items():
            self.assertEqual(pack["map"].lower(), map_name)
            self.assertTrue((WEB / "public" / f"{map_name}.png").exists())
            # Agent slice: only agents with enough contacts to read.
            self.assertTrue(pack["by_agent"], map_name)
            for agent, profile in pack["by_agent"].items():
                self.assertGreaterEqual(profile["contacts"], 10,
                                        f"{map_name}:{agent}")
            sectors = {c["sector"] for c in pack["callouts"]}
            self.assertTrue({"A", "B", "Mid"} <= sectors, map_name)
            self.assertEqual(
                sum(p["contacts"] for p in pack["by_circuit"].values()),
                pack["contacts"], map_name)

    def test_counts_add_up(self):
        for name, p in self.profiles.items():
            self.assertEqual(sum(p["outcomes"].values()) + p["unknown"],
                             p["contacts"], name)

    def test_no_timing_or_position_under_three(self):
        for name, p in self.profiles.items():
            for cast in p["aim_arrows"] + p["cast_markers"]:
                self.assertGreaterEqual(cast["n"], 3, name)
            for replay in p["anchor_replays"]:
                for beat in replay["utility_beats"]:
                    self.assertGreaterEqual(beat["n"], 3, name)
                for b in replay["branches"]:
                    for cast in b["escape_casts"]:
                        self.assertGreaterEqual(cast["count"], 3, name)
                    if b["count"] < 3:
                        self.assertFalse([k for k, v in b.items() if
                                          k.startswith("median_")
                                          and v is not None], name)

    def test_cues_match_forecast(self):
        for name, p in self.profiles.items():
            f, cue = p["forecast"], p["punish_cue"]
            if f["split"]:
                self.assertIn("Outcomes are split", cue, name)
            elif f["confidence_tier"] == "low":
                self.assertIn("Small sample", cue, name)
            elif "no destination repeated" in cue:
                self.assertIn(f"{f['top']['count']} of {f['known_rounds']} "
                              "known rounds", cue, name)
                self.assertNotIn("toward", cue, name)
            else:
                self.assertIn(f"of {f['top']['count']} rounds with that "
                              "outcome", cue, name)


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/app.js":
            return super().do_GET()
        body = (WEB / "app.js").read_bytes() + CLICK_PRINT.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@unittest.skipUnless(CHROME, "Chrome or Chromium not installed")
class PrintedBrief(unittest.TestCase):
    def test_brief_prints_on_one_page(self):
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(WEB)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        views = ("view=player", "view=baseline", "view=baseline&tilt=1",
                 "map=ascent&view=baseline", "map=ascent&view=agent-jett")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            try:
                # Sequential: five parallel headless Chromes starve a
                # small PC and the first job times out before printing.
                for i, view in enumerate(views):
                    subprocess.run(
                        [CHROME, "--headless=new", "--disable-gpu",
                         "--no-sandbox", "--disable-dev-shm-usage",
                         f"--user-data-dir={tmp}/profile{i}",
                         "--virtual-time-budget=4000",
                         "--no-pdf-header-footer",
                         f"--print-to-pdf={tmp}/{i}.pdf",
                         f"http://127.0.0.1:{server.server_port}/?{view}"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=60, check=True)
            finally:
                server.shutdown()
                server.server_close()
            for i, view in enumerate(views):
                pdf = Path(tmp, f"{i}.pdf").read_bytes()
                pages = len(re.findall(rb"/Type\s*/Page\b", pdf))
                self.assertEqual(pages, 1, view)
                # The map snapshot proves the Print handler ran.
                self.assertIn(b"/Subtype /Image", pdf, view)


if __name__ == "__main__":
    unittest.main()
