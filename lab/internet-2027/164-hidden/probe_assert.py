"""Native probe assertion gates; no empty or failed response is evidence of privacy."""
import json
def checked_search(query,public,private,marker):
    assert len({public,private,marker})==3 and all((public,private,marker))
    for term,expected in [(public,[{'room':0,'title':public}]),(private,[]),(marker,[])]:
        code,body=query(term)
        assert code==200 and isinstance(body,dict) and isinstance(body.get('search'),list),(term,code,body)
        assert body['search']==expected,(term,expected,body['search'])
def checked_surface(surface,response,marker,private,seq):
    code,b=response
    assert code==200 and isinstance(b,dict) and 'error' not in b,(surface,code,b)
    if surface=='/api/events':
        assert isinstance(b.get('events'),list) and b.get('head_seq',-1)>=seq and b.get('last_seq',-1)>=seq,(surface,b)
        assert [e for e in b['events'] if isinstance(e,dict) and e.get('seq')==seq]==[{'seq':seq,'kind':'private','subject':None,'payload':{'type':'private'}}],b
    elif surface=='/api/world':
        assert isinstance(b.get('residents'),list) and len(b['residents'])==8 and any(r.get('id')==2 for r in b['residents']) and isinstance(b.get('posts'),list) and isinstance(b.get('now_minutes'),int),surface
    elif surface=='/api/news':
        assert isinstance(b.get('items'),list) and isinstance(b.get('date'),str) and b['date'] and isinstance(b.get('overview'),dict),surface
    elif surface=='/api/resident/2':
        assert b.get('id')==2 and isinstance(b.get('name'),str) and b['name'] and isinstance(b.get('mail'),list) and isinstance(b.get('social'),dict),surface
    else:raise AssertionError(surface)
    text=json.dumps(b,ensure_ascii=False)
    assert all(v not in text for v in [marker,private,'club_move']),(surface,'private fields visible')

