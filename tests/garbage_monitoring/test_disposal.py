"""No downloads, real evidence encoding, deterministic controlled trajectories."""
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
import numpy as np

from garbage_monitoring.config import settings, validate, destination
from garbage_monitoring.pipeline import Service
from garbage_monitoring.temporal import Reasoner
from garbage_monitoring.vision import Scene

FULL = [[[0,0],[1,0],[1,1],[0,1]]]
POLICY = validate({"monitored_zones": FULL})
SIZE = (640,320)
CFG = dict(settings(),mode="review",enable_selective_pose=False,enable_scene_change=False,
           background_warmup_seconds=.1, minimum_persistence_seconds=.7,
           retrieval_grace_seconds=1., post_event_seconds=1.3)


def person(x, who=1, label="person"):
    return dict(id=who, label=label, bbox=(x-15,60,x+15,160),confidence=.92)


def litter(x, y=110, oid=1):
    return dict(id=oid,label="can",bbox=(x-5,y-5,x+5,y+5),confidence=.88)


def clip(kind="throw", offset=0, who=1, count=43):
    for i in range(count):
        x = offset+50+5*i
        actor = person(x, who, "truck" if kind=="vehicle" else "person")
        a, b = x, 110
        if i >= 10:
            a,b = {"throw":(185+offset,155), "vehicle":(175+offset,155),
                   "placement":(95+offset,120), "drop":(95+offset,180)}.get(kind, (x,110))
        yield i/10, [actor],[litter(a,b,who)]


def play(data, policy=POLICY):
    r = Reasoner(CFG, policy)
    return [e for t,p,g in data for e in r.step(t,SIZE,p,g)]


class Behavior(unittest.TestCase):
    def test_five_different_passers(self):
        for delay in (0,90,120):
            self.assertFalse(play((i/10,[person(80,i)] if delay<=i<delay+5 else [],[litter(80)])
                                  for i in range(delay+45)))

    def test_one_passer(self):
        self.assertFalse(play((i/10,[person(30+3*i)],[litter(80)]) for i in range(60)))

    def test_carry(self):
        self.assertFalse(play(clip("carry")))

    def test_visible_events(self):
        for kind in ("throw","drop","placement","vehicle"):
            with self.subTest(kind=kind):
                rows = play(clip(kind))
                self.assertEqual([r["action"] for r in rows],["bulk_dumping" if kind=="vehicle" else kind])

    def test_bin_and_collection(self):
        for k in ("authorized_bin_zones","permitted_collection_zones","exclusion_zones"):
            self.assertFalse(play(clip(), dict(POLICY, **{k:FULL})))
        self.assertFalse(play(clip(),{}))

    def test_retrieval(self):
        self.assertFalse(play((t,p,[litter(150+100*t)] if t>=1.6 else g) for t,p,g in clip()))

    def test_pickup(self):
        self.assertFalse(play([(i/10,[],[litter(50)]) for i in range(15)]+
                              [(t+1.5,p,g) for t,p,g in clip()]))

    def test_no_actor_exit_on_detection_loss(self):
        self.assertFalse(play((t,p if t<1.1 else [],g) for t,p,g in clip("placement")))

    def test_tracking_swap(self):
        self.assertFalse(play((t,[person(50+t*50,int(t*10))],g) for t,p,g in clip()))

    def test_transfer(self):
        self.assertFalse(play((t,p+[person(185,2)] if t>=1 else p,g) for t,p,g in clip()))

    def test_fallback_id(self):
        self.assertFalse(play((t,[dict(p[0],tracked=False)],g) for t,p,g in clip()))

    def test_wind(self):
        self.assertFalse(play((i/10,[],[litter(80+i*5)]) for i in range(60)))

    def test_drift_after_release(self):
        self.assertFalse(play((t,p,[litter(185+50*(t-1),155)] if t>=1 else g) for t,p,g in clip()))

    def test_gap(self):
        self.assertFalse(play((t if t<1.5 else t+39,p,g) for t,p,g in clip()))

    def test_two_episodes(self):
        rows = play((t,p+q,g+h) for (t,p,g),(_,q,h) in zip(clip(),clip(offset=275,who=2)))
        self.assertEqual([r["actor_id"] for r in rows],[1,2])

    def test_repeated_samples(self):
        self.assertFalse(play((0,p,g) for t,p,g in clip()))

    def test_invalid_policy(self):
        for value in ({"bad":[]}, {"monitored_zones":[[[0,0],[1,0],[1,2]]]},None):
            with self.assertRaises(ValueError):
                validate(value)
        self.assertEqual(destination(POLICY, (-1, 0), SIZE),"unknown")

    def test_scene_change(self):
        rng = np.random.default_rng(37)
        img = rng.integers(0,100,(180,320,3),dtype=np.uint8)
        scene = Scene()
        scene.update(img,[person(240)],0,True,.5)
        img[60:70,70:80] = 250
        patches = [reg for i in range(1,20) for reg in scene.update(img,[],i/10,True,.5)]
        self.assertEqual(len(patches),1)
        scene.update(np.roll(img,30,axis=1),[],2,True,.5)
        self.assertFalse(scene.stable)


class Integration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"reviews.db"
        self.svc = Service(self.path, CFG)
        self.svc.configure("a",POLICY)
        self.im = np.zeros((320,640,3),np.uint8)
        self.ctx = {}

    def process(self, svc=None):
        svc = svc or self.svc
        for t,p,g in clip():
            svc.process(self.ctx,"a",t,self.im,p,None,g)

    def test_real_evidence(self):
        self.process()
        db = self.svc.repo
        self.assertEqual(len(db.list()),1)
        row = db.list()[0]
        self.assertEqual(row["status"],"pending")
        self.assertTrue(db.frame(row["id"],0).startswith(b"\xff\xd8"))
        self.assertTrue(db.decide(row["id"],"confirmed","admin"))
        self.assertFalse(db.decide(row["id"],"confirmed","admin"))
        self.assertEqual(len(Service(self.path,CFG).repo.list(unprojected=True)),1)

    def test_shadow(self):
        svc = Service(self.path,dict(CFG, mode="shadow"))
        self.process(svc)
        self.assertEqual(len(svc.recent),1)
        self.assertFalse(svc.repo.list())

    def test_storage_failure(self):
        with patch.object(self.svc.repo,"save",side_effect=OSError("simulated")):
            self.process()
        self.assertFalse(self.svc.repo.list())
        self.assertGreater(self.svc.health["a"]["failures"],0)

    def test_backlogged_live_frame(self):
        import time
        self.ctx["disposal_capture"] = time.monotonic()-5
        self.process()
        self.assertFalse(self.svc.repo.list())
        self.assertEqual(self.svc.health["a"]["stale"],43)

    def test_unconfigured_source(self):
        self.svc.configure("a",{})
        self.process()
        self.assertFalse(self.svc.repo.list())

    def test_unrelated_policy_refresh(self):
        for t,p,g in clip():
            if t == 1.5:
                self.svc.configure("b",POLICY)
            self.svc.process(self.ctx,"a",t,self.im,p,None,g)
        self.assertEqual(len(self.svc.repo.list()),1)

    def test_new_source_same_context(self):
        self.svc.configure("b",POLICY)
        for t,p,g in clip():
            self.svc.process(self.ctx,"a" if t<1.5 else "b",t,self.im,p,None,g)
        self.assertFalse(self.svc.repo.list())

    def test_policy_refresh(self):
        for t,p,g in clip():
            if t == 1.5:
                self.svc.configure("a",POLICY)
            self.svc.process(self.ctx,"a",t,self.im,p,None,g)
        self.assertFalse(self.svc.repo.list())

    def test_motion_inspection_budget(self):
        with patch("garbage_monitoring.vision.Inspector.crop",return_value={"label":"can","confidence":.8}) as crop:
            for t,p,g in clip():
                self.svc.process(self.ctx,"a",t,self.im,p,object(),g)
            self.assertEqual(crop.call_count,1)
            self.assertEqual(self.svc.repo.list()[0]["release_crop"]["label"],"can")

    def test_recording_expiry(self):
        self.process()
        repo = self.svc.repo
        uid = repo.list()[0]["id"]
        with repo.db() as db:
            db.execute("UPDATE reviews SET created=0")
        repo.purge()
        self.assertIsNone(repo.frame(uid,0))
        self.assertEqual(repo.list()[0]["status"],"expired")

    def test_camera_and_reset(self):
        b = {}
        for t,p,g in clip():
            if t == 1.5:
                self.ctx["disposal_epoch"] = 1
            self.svc.process(self.ctx,"a",t,self.im,p,None,g)
            self.svc.process(b,"b",t,self.im,[],None,g)
        self.assertNotEqual(b["disposal_stream"].generation,self.ctx["disposal_stream"].generation)
        self.assertFalse(self.svc.repo.list())
