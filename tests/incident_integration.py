"""Exercise actual camera rules and disposal review against private temporary stores."""
from pathlib import Path
import tempfile
from unittest.mock import patch
import numpy as np
from evaluation.garbage.replay import isolate
from tests.garbage_monitoring.test_disposal import CFG, POLICY, clip


def run(root):
    isolate(root,"review")
    from backend import dashboard as dp
    assert dp.incidents.path.is_relative_to(root)
    frame=np.zeros((320,640,3),np.uint8)
    roi=np.int32([[10,20],[600,20],[600,300],[10,300]])
    ctx=dict(camera_id="lab",camera_name="Lab",disposal_source="file",disposal_file="controlled.mp4",
             garbage_tracks={},trespass_tracks={},nopark_tracks={},garbage_model=object(),coco_model=object(),
             zones={"trespass_zone":roi})
    def actor(x, tid):
        return dict(id=tid,label="person",bbox=(x-25,50,x+25,150),ground_point=(x,150),
                    center=(x,100),confidence=.95)
    with patch.object(dp,"run_person_vehicle_detection") as detector, patch.object(dp.disposal,"process",return_value=[]):
        for epoch in range(2):
            ctx["disposal_epoch"]=epoch
            for i in range(92):
                people=[actor(120,1 if i<25 else 3),actor(130,2)] if i<47 else []
                if i in (23,24):
                    people=people[1:]
                if i>=73:
                    people=[actor(120,3)]
                detector.return_value=people,[]
                dp.process_frame(frame,ctx,i/10)
            assert len(dp.violation_history)==3,dp.violation_history
            assert len({e["incident_id"] for e in dp.violation_history})==3
            dp.incidents.finish(ctx)
        dp.incidents.new_session("lab")
        detector.return_value=[actor(120,1)],[]
        for i in range(16):
            dp.process_frame(frame,ctx,i/10)
        dp.incidents.finish(ctx)
        assert len(dp.violation_history)==4
    print("PASS simultaneous close tracks, ID change, occlusion, re-entry, loop, deliberate session")
    dp.disposal.cfg.update(CFG)
    dp.disposal.configure("lab",POLICY)
    for t,people,objects in clip():
        state=dp.incidents.begin(ctx,"lab","Lab",t,frame,1)
        dp.incidents.observe(state,frame,people)
        dp.disposal.process(ctx,"lab",t,frame,people,None,objects)
    dp.incidents.finish(ctx)
    dp.incidents.drain()
    assert len(dp.violation_history)==4
    uid=dp.disposal.recent[-1]["id"]
    c=dp.app.test_client()
    with c.session_transaction() as session:
        session["_csrf_token"]="local"
    with patch.object(dp.auth,"_load_session_user",return_value=dict(id=1,role="admin",username="tester")):
        path="/api/incidents/"+uid
        row=c.get(path).json
        assert row["review"]=="pending" and any(a["role"]=="clip" for a in row["assets"])
        url="/api/garbage/reviews/"+uid+"/decision"
        assert c.post(url,json=dict(decision="confirmed")).status_code==403
        for _ in range(2):
            assert c.post(url,headers={"X-CSRFToken":"local"},json=dict(decision="confirmed")).status_code==200
        accepted=c.get(path).json
        assert accepted["review"]=="accepted" and len(accepted["decisions"])==1
        assert accepted["assets"]==row["assets"] and len(dp.violation_history)==5
        assert dp._counts_from_history()[1]==0
    with patch.object(dp.auth,"_load_session_user",return_value=dict(id=2,role="operator",username="viewer")):
        assert [a["role"] for a in c.get(path).json["assets"]]==["annotated"]
    print("PASS disposal candidate to evidence to authorized, idempotent acceptance, no asset changes")
    dp.camera_manager.stop_all()


if __name__=="__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        run(Path(folder))
