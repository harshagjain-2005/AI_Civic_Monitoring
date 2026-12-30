"""Storage and geometric invariants independent of the Flask server."""
from unittest import TestCase
from backend import zones
from garbage_monitoring.action_runtime import supported
from garbage_monitoring.config import destination

FULL = [[0,0],[1,0],[1,1],[0,1]]


class Geometry(TestCase):
    def test_overlap_interior_beats_boundary_without_overriding_allowed_areas(self):
        left = [[0,0],[.5,0],[.5,1],[0,1]]
        for polys in ([left, FULL], [FULL, left]):
            policy = {"monitored_zones":polys}
            self.assertEqual(destination(policy,(50,50),(100,100)), "monitored")
            policy["authorized_bin_zones"] = [left]
            self.assertEqual(destination(policy,(50,50),(100,100)), "authorized")
            policy["exclusion_zones"] = [FULL]
            self.assertEqual(destination(policy,(50,50),(100,100)), "excluded")

    def test_reference_rounding_and_dwell(self):
        base = zones.migrate("src", {}, {}, "")
        row = zones.new_zone("src", "no_parking", FULL, 1, "")
        with self.assertRaises(ValueError):
            zones.build("src",base,[dict(row,points=[[0,0],[1,0],[1,.001]])],320,240)
        for invalid in [0, True, float("nan"), 86401, "5"]:
            with self.assertRaises(ValueError):
                zones.build("src",base,[dict(row,dwell_seconds=invalid)],320,240)
        doc = zones.build("src",base,[dict(row,dwell_seconds=8.5)],320,240)
        self.assertEqual(zones.project(doc)["regions"][0]["dwell_seconds"],8.5)
        for size in [(0,240), (-1,240), (320,None), (320,float('inf'))]:
            with self.assertRaises(ValueError):
                zones.project(doc,*size)

    def test_migrate_legacy_preserves_id_and_coverage(self):
        old = dict(reference_width=640, reference_height=480,
                   trespass_zone=[[0,0],[0,0],[640,0],[640,480],[0,480],[0,0]])
        a = zones.migrate("a",old,{},"first")
        b = zones.migrate("a",old,{},"later")
        self.assertEqual(a["zones"][0]["id"],b["zones"][0]["id"])
        self.assertEqual(a["zones"][0]["points"],FULL)
        self.assertEqual(zones.project(a,1280,960)["trespass_zone"][2].tolist(),[1280,960])

    def test_deletion_wins_over_old_policy(self):
        policy = {"monitored_zones":[FULL]}
        a = zones.migrate("a",{},policy,"then")
        b = zones.build("a",a,[],1920,1080)
        c = zones.migrate("a",zones.persisted(b),policy,"later")
        self.assertFalse(c["zones"])
        self.assertTrue(c["disposal_managed"])

    def test_many_same_type(self):
        source = zones.migrate("src",{},{}, "then")
        items = [zones.new_zone("src","monitored_zones",FULL,n,"then") for n in range(40)]
        new = zones.build("src",source,items,800,600)
        self.assertEqual(len(zones.policy_for(new["zones"])["monitored_zones"]),40)

    def test_hidden_is_still_enabled(self):
        a = zones.migrate("a",{},{"monitored_zones":[FULL]},"then")
        row = a["zones"][0]
        b = zones.build("a",a,[dict(row,visible=False)],640,480)
        self.assertTrue(supported(zones.policy_for(b["zones"])))
        self.assertTrue(zones.project(b)["configured"])
        c = zones.build("a",b,[dict(row,enabled=False)],640,480)
        self.assertFalse(zones.project(c)["configured"])

    def test_normalized_priority_and_unchanged_dates(self):
        a = zones.migrate("a",{"normalized":{"trespass_zone":FULL},
                                "trespass_zone":[[2,2],[4,2],[4,4]]},{},"then")
        b = zones.build("a",a,a["zones"],320,240)
        self.assertEqual(a["zones"],b["zones"])
        self.assertEqual(b["zones"][0]["updated_at"],"then")
        self.assertEqual(zones.project(b)["trespass_zone"][1].tolist(),[320,0])

    def test_wrong_source(self):
        a = zones.migrate("a",{},{},"then")
        with self.assertRaises(ValueError):
            zones.build("a",a,[zones.new_zone("b","no_parking",FULL,1,"then")],640,480)

    def test_crossings_and_foldback(self):
        for pts in ([[0,0],[.8,.8],[0,1],[1,0]], [[0,0],[.6,0],[.4,0],[1,1],[0,1]],
                    [[0,0],[1,0],[1,1],[.5,0],[0,1]]):
            with self.assertRaises(ValueError):
                zones.validate_polygon(pts)
        zones.validate_polygon([[0,0],[1,0],[1,1],[.5,.45],[0,1]])
