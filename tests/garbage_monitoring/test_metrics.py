import unittest
from evaluation.garbage.score import score, tracking
from tests.garbage_monitoring.test_disposal import CFG, POLICY, SIZE, clip, person, litter, play
from garbage_monitoring.temporal import Reasoner


class Metrics(unittest.TestCase):
    def setUp(self):
        self.label = dict(camera_id="a",action="throw",eligible=11,end=15,release=1,
                          landing=[50,50],tolerance_px=10,actor="actor0")
        self.pred = dict(camera_id="a",action="throw",time=12,release=1,
                         bbox=[45,40,55,50],linked_actor="actor0")
        self.gt = dict(sha256="abc",fully_annotated=True,analyzed_seconds=100,events=[self.label])
        self.result = dict(sha256="abc",source_seconds=100,events=[self.pred])

    def test_missing_labels(self):
        for field in ({"fully_annotated":False},{"sha256":"different"}):
            with self.assertRaises(ValueError):
                score(dict(self.gt,**field),self.result)

    def test_duplicates(self):
        r = score(self.gt,dict(self.result,events=[self.pred]*2))
        self.assertEqual((r["tp"],r["fp"],r["duplicate_alerts"],r["fn"]),(1,1,1,0))
        self.assertEqual(r["association_accuracy"],1.)

    def test_camera_time_and_region(self):
        for override in (dict(time=9),dict(camera_id="b"),dict(bbox=[200,200,210,210])):
            r = score(self.gt,dict(self.result,events=[dict(self.pred,**override)]))
            self.assertEqual((r["tp"],r["fp"],r["fn"]),(0,1,1))

    def test_empty(self):
        r = score(dict(self.gt,events=[]),dict(self.result,events=[]))
        self.assertIsNone(r["recall"])
        self.assertIsNone(r["precision"])

    def test_tracking(self):
        self.assertEqual(tracking([(1,31),(1,31),(1,45),(2,None)]),dict(idf1=4/7,switches=1))


class Motion(unittest.TestCase):
    def test_settled_id_switch(self):
        rows = play((t,p,[dict(g[0],id=22)] if t>1.5 else g) for t,p,g in clip())
        self.assertEqual(len(rows),1)

    def test_stationary_hand_release(self):
        for wrist,expected in ((None,0),(.05,1)):
            r = Reasoner(CFG,POLICY)
            results = []
            for i in range(43):
                a = person(100 if i < 10 else 100-(i-10)*4)
                obj = litter(100,120-i*5) if i<10 else litter(190,155)
                results.extend(r.step(i/10,SIZE,[a],[obj],inspect=lambda a,p: wrist))
            self.assertEqual(len(results),expected)

    def test_observed_departure(self):
        self.assertFalse(play((t,p if t<1.3 else [],g) for t,p,g in clip("vehicle")))

    def test_no_recovery_with_ambiguous_items(self):
        self.assertFalse(play((t,p,[dict(g[0],id=22),dict(g[0],id=23)] if t>1.5 else g)
                              for t,p,g in clip()))

    def test_occlusion_does_not_prove_disposal(self):
        self.assertFalse(play((t,p,g if t<1 else []) for t,p,g in clip()))
