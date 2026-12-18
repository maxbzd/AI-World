"""Exact Jaccard threshold indexing. Candidate reduction only; verifies full intersection."""
from collections import defaultdict
from math import ceil
class NearIndex:
    def __init__(self):
        self.names={};self.postings=defaultdict(list);self.rows=[]
    def add(self,grams):
        ids=frozenset(self.names.setdefault(g,len(self.names)) for g in grams)
        i=len(self.rows);self.rows.append(ids)
        for k in ids:self.postings[k].append(i)
    def matches(self,grams):
        # At 0.82 a match needs at least ceil(.82*query_length) shared tokens.
        # Any fixed subset of length q - ceil(.82*q) + 1 must therefore contain a shared token.
        if not grams:return False
        ids={self.names[g] for g in grams if g in self.names}
        q=len(grams);required=(82*q+99)//100
        if len(ids)<required:return False
        # Truly novel query tokens could never contribute; consume them first in the prefix.
        prefix=sorted(ids,key=lambda i:len(self.postings[i]))[:len(ids)-required+1]
        candidates={i for k in prefix for i in self.postings[k]}
        for i in candidates:
            row=self.rows[i];n=len(row)
            if min(q,n)*100 < 82*max(q,n):continue
            shared=len(ids&row)
            if 100*shared>=82*(q+n-shared):return True
        return False

