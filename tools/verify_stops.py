#!/usr/bin/env python3
"""Smoke-check the route-stop selection (removing intermediate stops) on the demo maps."""
import copy
import logging
import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import animate_map as am  # noqa: E402

logging.disable(logging.CRITICAL)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def config(mode="redraw", *, fps=12, aspect=None):
    cfg = copy.deepcopy(am.DEFAULT_CONFIG)
    cfg["mode"] = mode
    cfg["output"].update(fps=fps, aspect=aspect, resolution=None)
    cfg["timing"].update(first_marker_delay_sec=0.3, initial_delay_sec=0.3, track_duration_sec=2.4,
                         pause_on_waypoints=True, waypoint_pause_duration_sec=0.2, final_delay_sec=0.5)
    cfg["redraw_settings"].update(line_color_bgr=[255, 0, 0], marker_color_bgr=[0, 0, 255],
                                  marker_text_color_bgr=[255, 255, 255], marker_font_path=None)
    return cfg


def demo_maps():
    clean = cv2.imread(os.path.join(ROOT, "examples", "demo_clean_map.jpg"), cv2.IMREAD_COLOR)
    track = cv2.imread(os.path.join(ROOT, "examples", "demo_track_map.jpg"), cv2.IMREAD_COLOR)
    require(clean is not None and track is not None, "could not read the synthetic demo maps")
    return clean, track


def detect_all(clean, track):
    cfg = config()
    mask = am.extract_track_mask(clean, track, cfg)
    pts, cum, skel = am.extract_path(mask, cfg)
    return am.detect_markers(mask, pts, cum, cfg, skel)


def verify_select_markers():
    mk = lambda label: {"label": label, "center": (0.0, 0.0), "radius": 8.0, "dist": 0.0}
    markers = [mk(label) for label in "ABCDE"]
    cfg = config()
    require(am.select_markers(markers, cfg) is markers, "no selection must keep the very same list")
    for keep in ([], None, [0, 1, 2, 3, 4]):
        cfg["waypoints"]["keep"] = keep
        require(am.select_markers(markers, cfg) is markers, f"keep={keep!r} must mean every stop")
    cfg["waypoints"]["keep"] = [2, 0, 4]
    kept = am.select_markers(markers, cfg)
    require([m["label"] for m in kept] == ["A", "C", "E"], "the kept stops must stay in route order")
    require(kept[0] is markers[0], "selection must reuse the detected marker dicts (they keep their letters)")
    cfg["waypoints"]["keep"] = [0, 1]
    require(len(am.select_markers(markers, cfg)) == 2, "two selected stops must be accepted")
    cfg["waypoints"]["keep"] = [0]
    require(am.select_markers(markers, cfg) is markers, "fewer than two stops must fall back to all stops")
    cfg["waypoints"]["keep"] = [1, 1, 3.0, True, -1, 9, "2"]
    kept = am.select_markers(markers, cfg)
    require([m["label"] for m in kept] == ["B", "D"],
            "duplicate, fractional, boolean and out-of-range entries must be ignored")
    cfg["waypoints"]["keep"] = "0,2,4"
    require(am.select_markers(markers, cfg) is markers, "a non-list selection must be ignored")
    print("PASS selection: order, letters, minimum two, invalid entries")


def verify_redraw_and_schedule(clean, track, all_markers):
    full = config()
    scene = am.Scene.prepare(full, clean, track)
    require([m["label"] for m in scene.markers] == ["A", "B", "C", "D", "E"], "demo map must detect A-E")
    require(scene.hidden_markers == [], "the default scene hides no stops")
    full_len = float(scene.cum[-1])

    cfg = config()
    cfg["waypoints"]["keep"] = [0, 2, 4]
    scene = am.Scene.prepare(cfg, clean, track)
    require([m["label"] for m in scene.markers] == ["A", "C", "E"], "kept stops must keep their letters")
    require([m["label"] for m in scene.hidden_markers] == ["B", "D"], "removed stops must be reported")
    require(np.allclose(scene.pts[0], all_markers[0]["center"]), "the route must start at the first kept stop")
    require(np.allclose(scene.pts[-1], all_markers[4]["center"]), "the route must end at the last kept stop")
    require(abs(float(scene.cum[-1]) - full_len) < 1.0, "keeping the endpoints must not shorten the route")

    # The animation stops only at C: pre + init + movement + one pause + final.
    pause_f = round(cfg["timing"]["waypoint_pause_duration_sec"] * cfg["output"]["fps"])
    expected = (round(cfg["timing"]["first_marker_delay_sec"] * cfg["output"]["fps"])
                + round(cfg["timing"]["initial_delay_sec"] * cfg["output"]["fps"])
                + round(cfg["timing"]["track_duration_sec"] * cfg["output"]["fps"])
                + pause_f + round(cfg["timing"]["final_delay_sec"] * cfg["output"]["fps"]))
    require(abs(len(scene.schedule) - expected) <= 1,
            f"the timeline should contain one stop, got {len(scene.schedule)} frames instead of ~{expected}")
    holds = [d for i, (d, _) in enumerate(scene.schedule)
             if i and 1e-6 < d < scene.cum[-1] - 1e-6 and abs(d - scene.schedule[i - 1][0]) < 1e-9]
    require(len(holds) > 0, "the kept intermediate stop must hold the frame")
    require(all(abs(d - scene.markers[1]["dist"]) < 1e-6 for d in holds),
            "only the kept stop C may pause the animation")

    # White letters of the drawn stops vs the plain route: B and D must not be drawn.
    final = scene.frame(scene.n_frames - 1)
    h, w = final.shape[:2]
    for marker in scene.hidden_markers:
        x, y = int(round(marker["center"][0])), int(round(marker["center"][1]))
        before = final[max(0, y - 4):y + 5, max(0, x - 4):x + 5].astype(np.int16)
        require(not np.any(np.all(np.abs(before - np.array([255, 255, 255], np.int16)) < 40, axis=2)),
                f"removed stop {marker['label']} must not be drawn")
    for marker in scene.markers:
        x, y = int(round(marker["center"][0])), int(round(marker["center"][1]))
        before = final[max(0, y - 5):y + 6, max(0, x - 5):x + 6].astype(np.int16)
        require(np.any(np.all(np.abs(before - np.array([255, 255, 255], np.int16)) < 40, axis=2)),
                f"kept stop {marker['label']} must be drawn with its letter")

    # Own times per segment are supplied for the kept stops only.
    custom = config()
    custom["waypoints"]["keep"] = [0, 2, 4]
    custom["timing"]["custom"] = {"enabled": True, "legs": [0.4, 0.6], "pauses": [0.3]}
    custom_scene = am.Scene.prepare(custom, clean, track)
    expected_custom = (round(custom["timing"]["first_marker_delay_sec"] * 12) + round(custom["timing"]["initial_delay_sec"] * 12)
                       + round(0.4 * 12) + round(0.3 * 12) + round(0.6 * 12) + round(custom["timing"]["final_delay_sec"] * 12))
    require(abs(len(custom_scene.schedule) - expected_custom) <= 1,
            "own times with two legs and one pause must fit the kept stops")
    print("PASS redraw: kept letters, trimmed route, only kept stops drawn and paused, custom timing")


def verify_two_stops(clean, track, all_markers):
    cfg = config()
    cfg["waypoints"]["keep"] = [1, 3]
    scene = am.Scene.prepare(cfg, clean, track)
    require([m["label"] for m in scene.markers] == ["B", "D"], "two arbitrary stops must be accepted")
    require(np.allclose(scene.pts[0], all_markers[1]["center"]), "two-stop route must start at the first kept stop")
    require(np.allclose(scene.pts[-1], all_markers[3]["center"]), "two-stop route must end at the last kept stop")
    require(abs(float(scene.cum[-1]) - (all_markers[3]["dist"] - all_markers[1]["dist"])) < 1.0,
            "two-stop route must be the stretch between them")
    # No intermediate stop: the movement is one uninterrupted leg.
    move_f = round(scene.cfg["timing"]["track_duration_sec"] * scene.fps)
    tail = scene.schedule[round(scene.cfg["timing"]["initial_delay_sec"] * scene.fps):]
    moving = [d for d, _ in tail[:move_f + 2]]
    require(all(b >= a - 1e-9 for a, b in zip(moving, moving[1:])),
            "a two-stop timeline must not pause on the way")
    print("PASS two stops: route trimmed between them, no intermediate pause")


def verify_reveal(clean, track, all_markers):
    cfg = config("reveal")
    cfg["waypoints"]["keep"] = [0, 2, 4]
    scene = am.Scene.prepare(cfg, clean, track)
    require([m["label"] for m in scene.markers] == ["A", "C", "E"], "reveal keeps the same stops")
    removed = scene.hidden_markers[0]                      # B
    x, y = int(round(removed["center"][0])), int(round(removed["center"][1]))
    radius = int(round(am.marker_outer_radius(clean, track, removed["center"], removed["radius"])))
    ring = scene.track[y - radius, x].astype(np.int16)      # where the white ring used to be
    require(np.abs(ring - clean[y - radius, x].astype(np.int16)).max() < 12,
            "the removed stop's ring must be erased from the revealed picture")
    bridge = scene.track[y, x].astype(np.int16)             # the letter used to be here
    require(np.abs(bridge - np.array([255, 122, 0], np.int16)).max() < 60,
            "the route must be redrawn through the erased stop instead of leaving a hole")
    require(not np.any(np.all(np.abs(scene.track[y - 2:y + 3, x - 2:x + 3].astype(np.int16)
                                    - np.array([255, 255, 255], np.int16)) < 40, axis=2)),
            "no letter may remain inside an erased stop")
    # The whole video still renders in reveal mode.
    for i in (0, scene.n_frames // 2, scene.n_frames - 1):
        require(scene.frame(i).size > 0, "reveal frames must render")
    print("PASS reveal: removed disc erased, line bridged, video still renders")


def main():
    clean, track = demo_maps()
    all_markers = detect_all(clean, track)
    require(len(all_markers) == 5, "the demo map must be detected as A-E")
    verify_select_markers()
    verify_redraw_and_schedule(clean, track, all_markers)
    verify_two_stops(clean, track, all_markers)
    verify_reveal(clean, track, all_markers)
    print("All stop-selection checks passed.")


if __name__ == "__main__":
    main()
