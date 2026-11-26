#!/usr/bin/env python3
"""Smoke-check marker detection on synthetic maps: touching stops, big letters, small markers."""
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

LINE = (255, 122, 0)
LETTER = (255, 255, 255)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def config():
    cfg = copy.deepcopy(am.DEFAULT_CONFIG)
    cfg["output"].update(aspect=None, resolution=None)
    return cfg


def make_maps(markers, *, marker_r=40, line_thickness=9, letter_size=64):
    """A clean map and the same map with a route, round stops and white letters drawn on it."""
    w, h = 900, 500
    rng = np.random.default_rng(1)
    clean = np.full((h, w, 3), (190, 205, 185), np.uint8)
    clean = np.clip(clean.astype(np.int16) + rng.integers(-12, 13, (h, w, 1), dtype=np.int16), 0, 255).astype(np.uint8)
    track = clean.copy()
    route = np.array([[x, y] for x, y in markers], np.int32).reshape(-1, 1, 2)
    if len(markers) > 1:
        cv2.polylines(track, [route], False, LINE, line_thickness, cv2.LINE_AA)
    for i, (x, y) in enumerate(markers):
        cv2.circle(track, (x, y), marker_r, LINE, -1, cv2.LINE_AA)
        label = am.label_for(i)
        scale = letter_size / 30.0
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 6)
        cv2.putText(track, label, (x - tw // 2, y + th // 2), cv2.FONT_HERSHEY_SIMPLEX, scale, LETTER, 6, cv2.LINE_AA)
    return clean, track


def detect(clean, track):
    cfg = config()
    clean, track, swapped, _ = am.check_inputs(clean, track, cfg)
    mask = am.extract_track_mask(clean, track, cfg)
    pts, cum, skel = am.extract_path(mask, cfg)
    return am.detect_markers(mask, pts, cum, cfg, skel)


def check_centers(markers, expected, name):
    require(len(markers) == len(expected), f"{name}: expected {len(expected)} markers, found {len(markers)}")
    for got, (x, y) in zip(markers, expected):
        require(np.hypot(got["center"][0] - x, got["center"][1] - y) < 1.5,
                f"{name}: marker {got['label']} is at {tuple(round(v, 1) for v in got['center'])}, expected {(x, y)}")


def verify_touching_stops():
    """Two stops whose discs touch must be two markers, not one merged blob (the app used to lose one)."""
    expected = [(150, 250), (400, 250), (470, 250), (800, 250)]
    clean, track = make_maps(expected)
    markers = detect(clean, track)
    check_centers(markers, expected, "touching stops")
    require([m["label"] for m in markers] == ["A", "B", "C", "D"], "touching stops must keep the route order")
    # The neck between the two discs must not become a third marker.
    require(all(abs(m["center"][0] - 435) > 5 for m in markers), "a saddle between discs must not be a marker")
    print("PASS touching stops: two neighbouring circles detected separately, no saddle marker")


def verify_chain_of_touching_stops():
    """Three stops in a row whose discs all touch must still be three separate markers."""
    expected = [(200, 250), (400, 250), (470, 250), (540, 250), (800, 250)]
    clean, track = make_maps(expected, marker_r=36, line_thickness=9, letter_size=48)
    markers = detect(clean, track)
    check_centers(markers, expected, "chain of touching stops")
    print("PASS touching chain: three neighbouring circles stay three markers")


def verify_big_unfilled_letters():
    """A large letter that the morphological closing does not fill must still give exactly one centre."""
    expected = [(100, 250), (350, 250), (600, 250), (820, 250)]
    clean, track = make_maps(expected, marker_r=40, letter_size=64)
    markers = detect(clean, track)
    check_centers(markers, expected, "big letters")
    print("PASS big letters: an unfilled letter hole does not split a marker")


def verify_small_and_separated_stops():
    expected = [(100, 250), (350, 250), (600, 250), (820, 250)]
    clean, track = make_maps(expected, marker_r=14, line_thickness=7, letter_size=22)
    markers = detect(clean, track)
    check_centers(markers, expected, "small stops")
    clean, track = make_maps(expected, marker_r=36, line_thickness=9, letter_size=48)
    check_centers(detect(clean, track), expected, "separated stops")
    print("PASS separated and small stops: every circle is found exactly once")


def verify_no_stops():
    expected = [(100, 250), (820, 250)]
    clean, track = make_maps(expected, marker_r=6, line_thickness=6, letter_size=8)   # circles too thin to be stops
    markers = detect(clean, track)
    require(len(markers) == 0, f"a plain route must not produce markers, found {len(markers)}")
    print("PASS plain route: no markers invented")


def main():
    verify_touching_stops()
    verify_chain_of_touching_stops()
    verify_big_unfilled_letters()
    verify_small_and_separated_stops()
    verify_no_stops()
    print("All marker-detection checks passed.")


if __name__ == "__main__":
    main()
