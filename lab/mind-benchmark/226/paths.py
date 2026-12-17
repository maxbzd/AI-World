"""Regenerate sealed manifests or verify every artifact (not the hash of itself)."""
from pack import *
def files(names):
    return [{"path":s,"bytes":len((HERE/s).read_bytes()),"sha256":sha((HERE/s).read_bytes())} for s in sorted(names)]
def main():
    c=prepare();data=build();verify(data)
    srcs=[dict(source="maxbzd/AI-World:"+s,sha=h) for s,h in [("base",BASE),("203-train-only",F203),("211-model-boundary",F211)]]
    sets={"synthetic_authored":sum(z["origin"]=="authored" for z in c.values()),"core_played":sum(z["origin"]=="core" for z in c.values())}
    d=dict(schema_version="226.1",partition_unit="family_and_world_ancestry_before_translation",inputs=srcs,files=files(FILES+("actions.json","core.jsonl","predictions.json","source-audit.json","stories.psv","branches.psv","core-stories.psv")),family_counts=sets,actual_rows={k:len(v) for k,v in data.items()},model_input="observation only",preference_author="project synthetic; no human votes",income_sensitivity=bias(),source_scope="only allowlisted project-owned task data; no external distribution rights asserted",closed_set_comparison="not accessed; custodian-only, not verified",training_allowed_surface=["project train","preferences.jsonl (only observation, chosen, rejected for optimization)"],not_for_training=["validation.jsonl","uncertain.jsonl","forecasts.jsonl","outcomes.jsonl","any benchmark or exam set"])
    mode=sys.argv[1]
    def write_or_verify(p,b):
        if mode=="write":p.write_bytes(b)
        elif mode=="check":ck(p.read_bytes()==b,"manifest mismatch "+p.name)
        else:raise ValueError("mode")
    write_or_verify(HERE/"data-manifest.json",blob(d))
    names=list(FILES)+["data-manifest.json","PLAN.md","README.md","actions.json","predictions.json","core.jsonl","source-audit.json","stories.psv","core-stories.psv","branches.psv","test226.py","sources.py","play.rs","play.sh","pack.py","paths.py","verify.sh","semantic.md"]
    m=dict(schema_version="2.0.0",producer="AI World / #226 synthetic trajectories",created_at="2026-12-17T22:52:00+00:00",inputs=srcs,files=files(names),stage="local_reproduced",limits="zero paid/remote operations; CPU-only; 30 families; four agenda families played in two seeds",environment="lab",command="bash verify.sh REPO NEW_DIR",scope="training packet with separated private-to-the-model endpoints, not a blind benchmark or a trained model",blockers=["independent bilingual review unrun","closed-set custodian overlap check unavailable","no model/Windows/remote/release evaluation"])
    write_or_verify(HERE/"manifest.json",blob(m));print("verified",len(m["files"]),"payload files")
if __name__=="__main__":main()
