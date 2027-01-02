"""Run with: python3 -m unittest discover tests"""
import fcntl
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

TMP = tempfile.mkdtemp()
for name in ("DATA", "CONFIG", "STATE", "CACHE"):
    os.environ[f"XDG_{name}_HOME"] = f"{TMP}/{name.lower()}"
os.environ["XDG_RUNTIME_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).parent.parent))
from openstd import engine, paths  # noqa: E402
from openstd.settings import OPTIONS, PRESETS, Settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        paths.SETTINGS.unlink(missing_ok=True)

    def test_presets_survive_a_round_trip(self):
        s = Settings()
        for name in PRESETS:
            s.preset(name)
        s.places = [{"name": "A", "place_id": "1", "universe_id": "2"}]
        s.save()
        self.assertEqual(Settings().dump(), s.dump())
        self.assertEqual(stat.S_IMODE(paths.SETTINGS.stat().st_mode), 0o600)

    def test_the_realistic_preset_writes_the_highest_graphics(self):
        s = Settings()
        s.preset("Μέγιστα FPS")   # nothing low may survive the change
        s.preset("Ultra Realistic")
        for product in ("player", "studio"):
            out = engine.flags(s, product)
            self.assertEqual((out["DFIntDebugFRMQualityLevelOverride"], out["DFIntTextureQualityOverride"], out["FIntDebugForceMSAASamples"]), ("21", "3", "4"))
            self.assertFalse({"FFlagDebugSkyGray", "DFFlagDebugPauseVoxelizer", "FIntFRMMaxGrassDistance"} & set(out))
            self.assertEqual(s.get(product, "render_scale"), 100)

    def test_shaders_reach_the_runtime_and_change_during_a_game(self):
        s = Settings()
        self.assertEqual(engine.environment(s, "player")["ROSEMARY_LOOK_FILE"], str(paths.LOOK))
        self.assertNotIn("ROSEMARY_LOOK_FILE", engine.environment(s, "studio"))
        self.assertEqual(paths.LOOK.read_text(), "")   # off costs nothing
        s.set("player", "shader", "realistic")
        s.set("player", "shader_strength", 50)
        engine.write_look(s)
        look = dict(line.split("=") for line in paths.LOOK.read_text().splitlines())
        self.assertEqual((look["bloom"], look["exposure"], look["threshold"]), ("0.110", "1.015", "0.800"))
        s.set("player", "shader", "off")
        engine.write_look(s)
        self.assertEqual(paths.LOOK.read_text(), "")

    def test_bad_values_fall_back(self):
        raw = {"player": {"render_scale": 9999, "gpu": "x", "sky": "no"}, "places": [{"place_id": "1;rm"}, 3]}
        paths.write_atomic(paths.SETTINGS, json.dumps(raw))
        s = Settings()
        self.assertEqual((s.get("player", "render_scale"), s.get("player", "gpu"), s.get("player", "sky")), (100, "auto", True))
        self.assertEqual(s.places, [])

    def test_broken_file_is_kept(self):
        paths.write_atomic(paths.SETTINGS, "{oops")
        Settings()
        self.assertEqual(paths.SETTINGS.with_suffix(".broken.json").read_text(), "{oops")

    def test_products_are_separate(self):
        s = Settings()
        s.set("studio", "background_fps", 5)
        s.set("player", "background_fps", 0)
        self.assertEqual(engine.environment(s, "studio")["ROSEMARY_BACKGROUND_FPS"], "5")
        self.assertNotIn("ROSEMARY_BACKGROUND_FPS", engine.environment(s, "player"))
        self.assertNotIn("ROSEMARY_ULOCK_SPINS", engine.environment(s, "player"))
        s.set("player", "fast_wait", True)
        self.assertEqual(engine.environment(s, "player")["ROSEMARY_ULOCK_SPINS"], "10000")
        self.assertEqual(engine.environment(s, "studio")["ROSEMARY_SCREEN_REFRESH_RATE"], "120")


class LaunchTest(unittest.TestCase):
    def test_every_option_is_used(self):
        src = Path(engine.__file__).read_text()
        for o in OPTIONS:
            self.assertRegex(src, rf'["\']{o.key}["\']', o.key)

    def test_only_allowed_flags(self):
        s = Settings()
        s.set("player", "flags", json.dumps({"DFIntTaskSchedulerTargetFps": 9, "FFlagDebugSkyGray": True}))
        out = engine.flags(s, "player")
        self.assertIn("FFlagDebugSkyGray", out)
        self.assertLessEqual(set(out), engine.ALLOWED_FLAGS)

    def test_code_loaders_do_not_reach_roblox(self):
        bad = ("LD_PRELOAD", "VK_LAYER_PATH", "ROSEMARY_DYLD_INSERT_LIBRARIES")
        os.environ.update(dict.fromkeys(bad, "/x"))
        try:
            env = engine.environment(Settings(), "player")
        finally:
            for k in bad:
                del os.environ[k]
        self.assertFalse(set(bad) & set(env))

    def test_direct_frames_leave_enough_to_draw_into(self):
        s = Settings()
        s.set("player", "direct_present", True)
        for queue, drawables in ((0, "4"), (5, "4"), (8, "4")):
            s.set("player", "frame_queue", queue)
            self.assertEqual(engine.environment(s, "player")["ROSEMARY_METAL_DRAWABLES"], drawables)
        self.assertNotIn("ROSEMARY_DIRECT_PRESENT", engine.environment(s, "studio"))

    def test_slow_link_is_only_a_card_that_could_do_better(self):
        for now, best, slow in (("2.5", "16.0", True), ("16.0", "16.0", False), ("2.5", "2.5", False), ("Unknown", "16.0", False)):
            root = Path(tempfile.mkdtemp(dir=TMP))
            for card, vendor, a, b in (("card0", "0x8086", "2.5", "2.5"), ("card1", "0x10de", now, best)):
                d = root / card / "device"
                d.mkdir(parents=True)
                (d / "vendor").write_text(vendor)
                (d / "current_link_speed").write_text(a + " GT/s PCIe")
                (d / "max_link_speed").write_text(b + " GT/s PCIe")
            self.assertEqual(engine.slow_link(root=str(root)), slow, now)
            self.assertFalse(engine.slow_link("intel", str(root)))
        self.assertFalse(engine.slow_link(root="/nowhere"))

    def test_links(self):
        self.assertEqual(engine.product_of(engine.link_for("player", "1")), "player")
        self.assertEqual(engine.product_of(engine.link_for("studio", "1", "2")), "studio")
        self.assertEqual(engine.product_of("/a/B.RBXL"), "studio")
        with self.assertRaises(engine.Problem):
            engine.product_of("https://example.com")

    def test_health_line(self):
        line = ("health: 54 fps, slowest second 25, longest pause 109 ms; main thread 27% busy, 0% waiting for a processor; "
                "process 123%; clock 71% of its highest; video memory 1.7 of 2.3 GB; 80 mouse")
        paths.LOGS.mkdir(parents=True, exist_ok=True)
        (paths.LOGS / "player-1.log").write_text(line)
        h = engine.health("player")
        self.assertEqual((h["fps"], h["vram"]), (54, 1.7))
        (paths.LOGS / "player-1.log").write_text(line.replace("video memory 1.7 of 2.3 GB", "GPU 8%"))
        self.assertEqual((engine.health("player")["fps"], engine.health("player")["vram"]), (54, 0))

    def test_join_watch_reads_only_what_is_new(self):
        log = Path(tempfile.mkdtemp(dir=TMP)) / "a.log"
        log.write_text("start\nGame join fai")
        watch = engine.JoinWatch(log)
        self.assertIsNone(watch.look())
        with open(log, "a") as f:
            f.write("led: Not authorized to join\n")
        self.assertIn("κύριο place", watch.look())
        log.write_text("x\nReplicator created for player\n")
        self.assertEqual(engine.JoinWatch(log).look(), "")

    def test_running_survives_a_reused_process_id(self):
        names = {7: "player"}
        with mock.patch.object(engine, "_product", names.get), mock.patch.object(engine.os, "listdir", return_value=["7", "9", "self"]):
            self.assertEqual(engine.running_all(), {"player": [7]})
            names.clear()
            names[9] = "player"
            self.assertEqual(engine.running("player"), 9)
            names.clear()
            self.assertIsNone(engine.running("player"))

    def test_each_launch_finds_its_own_studio(self):
        parents = {20: 10, 21: 11, 10: 1, 11: 1}
        with mock.patch.object(engine, "running_all", return_value={"studio": [20, 21]}), mock.patch.object(engine, "_parent", parents.get):
            self.assertEqual((engine.started_by("studio", 10), engine.started_by("studio", 11)), (20, 21))
            self.assertIsNone(engine.started_by("studio", 12))

    def test_many_studios_but_one_game(self):
        with mock.patch.object(engine, "running", return_value=None), mock.patch.object(engine, "sweep") as sweep, \
                mock.patch.object(engine, "lock_login") as login:
            start, one, alone = engine.enter("studio")
            self.assertTrue(alone)
            fcntl.flock(one, fcntl.LOCK_SH)   # what run() does once it is up
            start.close()
            start, two, alone = engine.enter("studio")
            self.assertFalse(alone)
            start.close()
            engine.leave("studio", one)
            login.assert_not_called()
            engine.leave("studio", two)
            login.assert_called_once()
            sweep.assert_called_once()
            _, game, _ = engine.enter("player")
            with game, mock.patch.object(engine, "claim", lambda p, wait=0: None), self.assertRaises(engine.Problem):
                engine.enter("player")

    def test_nothing_is_swept_while_the_other_program_starts(self):
        with mock.patch.object(engine, "running_all", return_value={}), mock.patch.object(engine.subprocess, "run") as stop:
            with engine.claim("studio"):
                self.assertIsNone(engine.claim("studio"))
                engine.sweep("player")
            stop.assert_not_called()
            engine.sweep("player")
            stop.assert_called_once()


class UnpackTest(unittest.TestCase):
    def pack(self, *entries):
        path = Path(tempfile.mkdtemp(dir=TMP)) / "a.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, data, mode in entries:
                info = zipfile.ZipInfo(name)
                info.external_attr = mode << 16
                z.writestr(info, data)
        return path, path.parent / "out"

    def test_permissions_and_links(self):
        path, out = self.pack(("A.app/run", "x", 0o100755), ("A.app/now", "run", 0o120777), ("A.app/d", "y", 0o100644))
        engine.unpack(path, out)
        self.assertTrue(os.access(out / "A.app/run", os.X_OK))
        self.assertFalse(os.access(out / "A.app/d", os.X_OK))
        self.assertEqual((out / "A.app/now").read_text(), "x")

    def test_nothing_escapes(self):
        for entry in (("../evil", "x", 0o100644), ("/evil", "x", 0o100644), ("a/l", "../../evil", 0o120777), ("l", "/etc", 0o120777)):
            path, out = self.pack(entry)
            with self.assertRaises(engine.Problem, msg=entry[0]):
                engine.unpack(path, out)

    def test_manifest_sees_changes_but_not_our_flags(self):
        app = Path(tempfile.mkdtemp(dir=TMP)) / "A.app"
        (app / "Contents/MacOS/ClientSettings").mkdir(parents=True)
        (app / "Contents/_CodeSignature").mkdir()
        (app / "Contents/MacOS/A").write_text("1")
        before = engine.manifest(app)
        (app / "Contents/MacOS/ClientSettings/ClientAppSettings.json").write_text("{}")
        self.assertEqual(engine.manifest(app), before)
        (app / "Contents/MacOS/A").write_text("2")
        self.assertNotEqual(engine.manifest(app), before)

    def test_studio_is_not_trimmed_during_a_game(self):
        with mock.patch.object(engine, "running", return_value=1):
            self.assertFalse(engine.may_trim("studio", low_mb=0))
            self.assertTrue(engine.may_trim("studio", low_mb=10**9))
            self.assertTrue(engine.may_trim("player", low_mb=0))
        with mock.patch.object(engine, "running", return_value=None):
            self.assertTrue(engine.may_trim("studio", low_mb=0))

    def test_presets_do_not_slow_a_visible_game(self):
        from openstd.settings import PRESETS
        for name, p in PRESETS.items():
            self.assertTrue(p["player"]["background_fps"] == 0 or p["player"]["background_fps"] >= 60, name)
            self.assertFalse(p["player"]["huge_pages"], name)

    def test_place_profile_changes_only_its_own_place(self):
        from openstd.settings import RECORD, Settings
        f = Path(tempfile.mkdtemp()) / "s.json"
        s = Settings(f)
        s.places = [{"name": "a", "place_id": "11", "universe_id": "", "profile": RECORD}, {"name": "b", "place_id": "22", "universe_id": ""}]
        s.save()
        for link in ("roblox://experiences/start?placeId=11", "roblox-player:1+placelauncherurl:https%3A%2F%2Fx%3FplaceId%3D11%26a%3D1"):
            s = Settings(f)
            self.assertEqual(s.for_place(engine.place_of(link)), RECORD)
            self.assertEqual(engine.environment(s, "player")["ROSEMARY_SWAPCHAIN_IMAGES"], "8")
        for link in ("roblox://experiences/start?placeId=22", "roblox://experiences/start?placeId=111", ""):
            s = Settings(f)
            before = dict(s.values["player"])
            self.assertIsNone(s.for_place(engine.place_of(link)))
            self.assertEqual(s.values["player"], before)


if __name__ == "__main__":
    unittest.main()
