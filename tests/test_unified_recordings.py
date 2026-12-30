"""Recorded-camera measurement and publication boundaries, no model downloads."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from backend.incidents import Store
from backend.parking_geometry import stationary_point, wheel_contact


class RecordingMeasurements(unittest.TestCase):
    def test_ground_contact_requires_two_separated_sloping_rims(self):
        image = np.zeros((240,400,3),np.uint8)
        box = (0,0,400,240)
        self.assertIsNone(wheel_contact(image,box))
        cv2.circle(image,(70,130),20,(255,255,255),-1)
        self.assertIsNone(wheel_contact(image,box))
        cv2.circle(image,(320,202),19,(255,255,255),-1)
        x,y = wheel_contact(image,box)
        self.assertLess(abs(x-195),3)
        self.assertLess(abs(y-196),4)

    def test_body_reference_tracks_real_motion_without_integrating_creep(self):
        image = np.random.default_rng(2).integers(0,255,(300,500,3),dtype=np.uint8)
        point = (250,220)
        car = dict(tracked=True,bbox=(90,60,410,220),ground_point=point)
        _, ref = stationary_point(image,car,None)
        self.assertIsNotNone(ref)
        jittered = dict(car,ground_point=(255,221))
        self.assertEqual(stationary_point(image,jittered,ref)[0],point)
        for dx in range(1,14):
            moved = np.roll(image,dx,axis=1)
            current = dict(car,ground_point=(250+dx,220))
            self.assertEqual(stationary_point(moved,current,ref)[0],current["ground_point"])
        self.assertEqual(stationary_point(np.zeros_like(image),jittered,ref)[0],jittered["ground_point"])

    def test_live_source_cannot_be_promoted_by_demo_flag(self):
        with TemporaryDirectory() as tmp:
            store = Store(tmp,Path(tmp)/"evidence",[dict(id="cam",is_demo_footage=True)],worker=False)
            frame = np.zeros((64,96,3),np.uint8)
            for kind in ("stream","webcam"):
                state = store.begin(dict(disposal_source=kind),"cam","cam",0,frame,0)
                self.assertEqual(state["scope"],"live")

    def test_verified_file_rewind_and_explicit_session_all_categories(self):
        with TemporaryDirectory() as tmp:
            store = Store(tmp,Path(tmp)/"evidence",[dict(id="cam",is_demo_footage=True)],worker=False)
            frame = np.zeros((64,96,3),np.uint8)
            def play():
                ctx=dict(disposal_source="file",disposal_file="recording.mp4")
                state=store.begin(ctx,"cam","cam",0,frame,0)
                ids=[]
                for cat in ("garbage","trespassing","noparking"):
                    uid=store.key(state,cat,5,[10,10,30,40],automatic=True)
                    separate=store.key(state,cat,5,[60,10,80,40],automatic=True)
                    self.assertNotEqual(uid,separate)
                    ids.extend([uid,separate])
                store.finish(ctx)
                return ids
            first=play()
            self.assertEqual(first,play())
            store.new_session("cam")
            self.assertFalse(set(first).intersection(play()))

