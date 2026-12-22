import unittest
from probe_assert import checked_search,checked_surface
PUBLIC='Городская афиша';PRIVATE='Комната эха';MARKER='приватная реплика';SEQ=17
class Gates(unittest.TestCase):
    def test_search_detects_real_indexed_private_object(self):
        def query(q):return 200,{'search':[{'room':i,'title':v} for i,v in [(0,PUBLIC),(3,PRIVATE)] if q in v]}
        with self.assertRaises(AssertionError):checked_search(query,PUBLIC,PRIVATE,MARKER)
    def test_no_positive_control_is_not_success(self):
        with self.assertRaises(AssertionError):checked_search(lambda _: (200,{'search':[]}),PUBLIC,PRIVATE,MARKER)
    def test_error_and_wrong_shapes_do_not_pass(self):
        for route in ['/api/events','/api/world','/api/news','/api/resident/2']:
            for response in [(503,{}),(200,{}),(200,{'error':'no world'})]:
                with self.subTest(route=route,response=response), self.assertRaises(AssertionError):
                    checked_surface(route,response,MARKER,PRIVATE,SEQ)
    def test_feed_must_cover_actual_discussion_seq(self):
        response=(200,{'head_seq':19,'last_seq':19,'events':[{'seq':16,'kind':'private','subject':None,'payload':{'type':'private'}}]})
        with self.assertRaises(AssertionError): checked_surface('/api/events',response,MARKER,PRIVATE,SEQ)
    def test_exact_opaque_event_passes(self):
        checked_surface('/api/events',(200,{'head_seq':17,'last_seq':17,'events':[{'seq':SEQ,'kind':'private','subject':None,'payload':{'type':'private'}}]}),MARKER,PRIVATE,SEQ)
if __name__=='__main__':unittest.main()

