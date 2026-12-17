"""Audit exactly two granted #203 training files. Do not enumerate supplied directories."""
from pack import *
def audit(folder):
    old=[folder/k for k in PINS]
    for p in old:
        ck(p.is_file() and not p.is_symlink() and sha(p.read_bytes())==PINS[p.name],"unverified train input: "+p.name)
    train,targets=(readrows(p) for p in old)
    ck(len({r["case_id"] for r in train})==len(train)==960,"203 count")
    ck(all(r["split"]=="train" for r in train),"203 non-train")
    ck(len(targets)==len(train) and {r["case_id"] for r in train}=={r["case_id"] for r in targets},"203 join")
    family={r["family_id"] for r in train};ck(len(family)==30,"203 families")
    def stems(s):return {t[:5] for t in tokens(s) if len(t)>3}
    # Old observations contain repeated scaffolding. Compare the narrative and both resident-goal
    # spans separately to avoid diluting a copied goal with boilerplate; only permitted train data.
    old={l:[(r["family_id"],list(map(stems,(r["input"],r["rubric"]["goal"],r["rubric"]["other"])))) for r in train if r["language"]==l] for l in ("ru","uk")}
    highest=0.;count=0;top=None; hits=0;near=[]
    for s,c in prepare().items():
        for i,l in enumerate(("ru","uk")):
            g,story=stems(c["goals"][i]),stems(c["obs"][i])
            for fam,(source,first,second) in old[l]:
                count+=1
                score=max(jac(g,first),jac(g,second),jac(story,source))
                if score>highest:highest,top=score,(s,l,fam)
                if score>=0.6:hits+=1;near.append((s,l,fam))
    return {"legacy_files":PINS,"families":len(family),"rows":len(train),"targets":len(targets),"new_family_language_x_legacy_same_language":count,"maximum_stem_set_jaccard":round(highest,6),"closest":top,"flags_at_0.6":hits,"flagged_family_pairs":sorted(set(near)),"scope":"two pinned training files only; lexical screen, not proof of semantic novelty or hidden-set disjointness"}
if __name__=="__main__":print(enc(audit(Path(sys.argv[1]))))
