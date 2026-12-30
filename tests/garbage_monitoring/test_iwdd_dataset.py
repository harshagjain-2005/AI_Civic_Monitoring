"""Dataset invariants with synthetic metadata, no network or private video."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evaluation.garbage.iwdd import summarize
from evaluation.garbage.iwdd_dev import load_dev
from evaluation.garbage.iwdd_diagnose import analyze, localize
from evaluation.garbage.iwdd_scenes import groups
from evaluation.garbage.iwdd_split import check, eligible, EXPOSED, PREVIOUS
from evaluation.garbage.iwdd_validate import annotation


class DatasetTests(unittest.TestCase):
    def test_label_and_timing(self):
        data = dict(label="true",timestamp=3,metadata=dict(video_id="vid0001.mp4",
                    event_type="static dumping",lighting="low",time_of_day="night",
                    resolution="640x360",duration=10,frame_rate=25))
        def issues():
            return annotation(data,"vid0001.mp4",640,360,25,10)
        self.assertEqual(issues(),[])
        data["timestamp"] = 10
        self.assertIn("positive timing or type",issues())
        data.update(label="false",timestamp=-1)
        self.assertIn("negative timing or type",issues())
        data["metadata"]["event_type"] = "normal"
        self.assertEqual(issues(),[])
        data["metadata"]["frame_rate"] = 10
        self.assertEqual(issues(),["frame_rate"])
        data["timestamp"] = False
        self.assertIn("invalid label or onset",issues())

    def test_group_leakage_and_duplicates(self):
        g = groups([[1,4],[6,4]],[(6,8)])
        self.assertEqual(g[1],g[8])
        rows = [dict(id=i,group=i,sha256=str(i),reasons=[],official="train")
                for i in range(1,501)]
        splits = {"validation":rows[:1],"train":rows[1:]}
        check(splits)
        rows[1]["group"] = 1
        with self.assertRaisesRegex(ValueError,"Scene"):
            check(splits)
        rows[1]["group"] = 2
        rows[0]["official"] = "test"
        with self.assertRaisesRegex(ValueError,"official"):
            check(splits)
        rows[0].update(official="train",sha256="2")
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            check(splits)

    def test_manifest_tamper_fails_closed(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"splits"
            p.mkdir()
            (p/"validation.jsonl").write_text('{"official":"test"}')
            with self.assertRaisesRegex(ValueError,"locked manifest"):
                load_dev(Path(tmp))

    def test_timing_upper_bound(self):
        clip = dict(onset=4,frames=251,fps=25)
        self.assertFalse(eligible(clip,10,10))
        self.assertTrue(eligible(clip,2,7))
        self.assertFalse(eligible(clip,2,7,last=8.99))

    def test_unrelated_box_and_weak_proposal(self):
        cfg = dict(high_threshold=.2,background_warmup_seconds=2,post_event_seconds=7)
        clip = dict(onset=2,width=640,height=360)
        frame = dict(actors=[],t=2,stages={},stable=True,pending=0,gates={},
                     items=[dict(bbox=[200,200,220,220],confidence=.7,id=1,label="can"),
                            dict(bbox=[10,10,30,30],confidence=.11,id=None,label="bag")])
        diag = analyze(clip,[frame],cfg)
        self.assertTrue(diag["tracked"])
        self.assertFalse(diag["support"])
        hit = localize([[0,"bag",5,5,15,15]],[frame],clip,cfg)[0]
        self.assertTrue(hit["raw"])
        self.assertFalse(hit["tracked"])
        self.assertFalse(hit["high"])

    def test_late_and_duplicate(self):
        label = dict(label="true",metadata=dict(video_id="v.mp4"),timestamp=3)
        run = dict(path="v.mp4",frames=30,fps=10,source_seconds=30,
                   peak_rss_mb=10,gpu_mean_percent_peak_mib=None,
                   events=[dict(camera_id="v",release=15,time=25)])
        score = summarize([(label,run)])
        self.assertEqual((score["tp"],score["fp"],score["fn"]),(0,1,1))
        run["events"] = [dict(camera_id="v",release=4,time=11)]*2
        score = summarize([(label,run)])
        self.assertEqual((score["tp"],score["fp"],score["duplicates"]),(1,1,1))

    @unittest.skipUnless(Path("datasets/MIVIA-IWDD-500/splits/summary.json").is_file(),
                         "Optional local IWDD corpus")
    def test_real_corpus(self):
        from evaluation.garbage.iwdd_audit import audit
        from evaluation.garbage.iwdd_download import ROOT
        dev = load_dev()
        self.assertEqual(len(dev),60)
        self.assertFalse({x["id"] for x in dev} & (EXPOSED|PREVIOUS))
        self.assertTrue(all(x["official"]=="train" for x in dev))
        report = audit(ROOT)
        expected = json.loads(Path("evaluation/garbage/iwdd_lock.json").read_text())
        self.assertEqual(report["manifests"],expected["manifests"])
        self.assertEqual(report["frames"],308654)
