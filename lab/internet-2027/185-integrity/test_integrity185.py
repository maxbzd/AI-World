"""Small hand-calculated control only: these are not measurements of the game."""
from contextlib import closing
import copy, hashlib, importlib.util, json
from pathlib import Path
import sqlite3, subprocess, sys, tempfile, unittest

A=Path(__file__).resolve().parents[3]/'scripts/integrity185.py'
sp=importlib.util.spec_from_file_location('audit185',A);mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod)


class Test(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name);self.db=self.d/'copy #?%.db'
        self.c=sqlite3.connect(self.db);self.addCleanup(self.c.close)
        self.c.executescript('create table events(seq integer primary key,t integer,kind text,subject integer,payload text);create table meta(key text primary key,value text);')
        world='3'*32+'-'+'4'*16
        self.c.executemany('insert into meta values(?,?)',[('licensing170-instance',world[:32]),('licensing170-seal','99'),('now','0')])
        def add(k,obj,sub=None):
            seq=self.c.execute('select count(*)+1 from events').fetchone()[0];raw=json.dumps({'type':k,**obj})
            self.c.execute('insert into events values(?,?,?,?,?)',(seq,0,k,sub,raw))
            return seq,hashlib.sha256(raw.encode()).hexdigest()
        add('world_created',dict(seed=3))
        for i in [1,2,3]:add('born',dict(id=i,real=False),i)
        add('action_resolved',dict(id=1,actions=[dict(ok=True,primitive={'kind':'create_work'},effects=[[1,{'type':'start_work','work':dict(id=1,published=None,months_left=1)}]])]),1)
        add('work_monthly',dict(id=1,work=1,finished_quality=.8),1)
        h=hashlib.sha256()
        for row in self.c.execute('select * from events order by seq'):mod.prefix_update(h,row)
        balances={'resident:1':1,'resident:2':5,'resident:3':0,'company:9':0}
        steps=[];service={'operator':2,'key':'exhibit'}
        terms=dict(work=1,service=service,start=0,end=10,rights=['show'],author_bp=5000,price_minor=3,team=[{'resident':3,'bp':2500}],publisher={'bp':2500,'account':{'company':9}})
        def post(actor,key,op,legs,after):
            seq=7+len(steps)
            req=dict(world=world,expected=seq-1,minute=0,key=key,op=op)
            alloc=[dict(account={kind:who},minor=n) for kind,who,n in legs]
            _,sig=add('licensing170',{'record':dict(schema=2,seq=seq,actor=actor,input=req,transfers=alloc,rounding=2 if legs else 0,checksum=99)})
            steps.append(dict(actor=actor,request=req,observed=after,record_sha256=sig))
        post(1,'authorize',{'op':'grant','terms':terms},[],balances.copy())
        post(2,'once',{'op':'use','grant':7,'usage':'first','service':service,'right':'show'},
                [('resident',2,-3),('resident',1,1),('resident',3,1),('company',9,1)],{'resident:1':2,'resident:2':2,'resident:3':1,'company:9':1})
        self.c.commit()
        self.w=dict(schema='integrity185.witness/1',world=world,now=0,seed=3,start_seq=6,end_seq=8,prefix_sha256=h.hexdigest(),opening=balances,steps=steps,seal='99')

    def call(self,w=None,path=None):
        cmd=[sys.executable,str(A),str(path or self.db)]
        if w is not None:
            p=self.d/'w.json';p.write_text(json.dumps(w));cmd+=['--witness',str(p)]
        proc=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(proc.stderr,'')
        return proc.returncode,json.loads(proc.stdout)

    def test_fractional_split_and_actual_wallets(self):
        code,r=self.call(self.w);self.assertEqual(code,0);self.assertEqual((r['refundable_minor'],r['wallets_checked']),(3,4))
        self.assertEqual(r['net_minor'],{'resident:2':-3,'resident:1':1,'resident:3':1,'company:9':1})

    def test_no_witness_never_passes(self):self.assertEqual(self.call()[0],2)

    def update_receipt(self,seq,mutate):
        row=json.loads(self.c.execute('select payload from events where seq=?',(seq,)).fetchone()[0])
        step=self.w['steps'][seq-7];mutate(row['record'],step)
        raw=json.dumps(row);self.c.execute('update events set payload=? where seq=?',(raw,seq));self.c.commit()
        step['record_sha256']=hashlib.sha256(raw.encode()).hexdigest()

    def test_free_use_is_not_payment(self):
        def grant(r,step):
            r['input']['op']['terms']['price_minor']=0;step['request']=copy.deepcopy(r['input'])
        def use(r,step):
            r['rounding']=0;step['observed']=self.w['opening'].copy()
            for leg in r['transfers']:leg['minor']=0
        self.update_receipt(7,grant);self.update_receipt(8,use)
        self.assertEqual(self.call(self.w),(2,{'status':'unverified','reason':'no_positive_payout','valid_access_ops':1,'rows':8}))

    def test_positive_fully_refunded_still_money(self):
        _,raw=self.c.execute('select seq,payload from events where seq=8').fetchone()
        data=json.loads(raw);r=data['record'];r['seq']=9;r['input'].update(key='return',expected=8,op={'op':'refund','sale':8})
        for leg in r['transfers']:leg['minor']*=-1
        image=json.dumps(data);self.c.execute("insert into events values(9,0,'licensing170',null,?)",(image,));self.c.commit()
        self.w['end_seq']=9;self.w['steps'].append(dict(actor=2,request=r['input'],observed=self.w['opening'].copy(),record_sha256=hashlib.sha256(image.encode()).hexdigest()))
        code,out=self.call(self.w);self.assertEqual((code,out['refundable_minor'],out['net_minor']),(0,0,{}))

    def test_explicit_null_local_source_normalizes(self):
        self.w['steps'][0]['request']['op']['terms']['source']=None
        self.assertEqual(self.call(self.w)[0],0)

    def test_omitted_empty_publisher_normalizes_but_named_wallet_required(self):
        # First, dropping a real company from the authored intent must still fail.
        del self.w['steps'][0]['request']['op']['terms']['publisher']
        self.assertEqual(self.call(self.w)[1]['reason'],'intent_changed')
        def grant(r,step):
            r['input']['op']['terms'].update(publisher=None,author_bp=7500)
            step['request']=copy.deepcopy(r['input']);del step['request']['op']['terms']['publisher']
        def use(r,step):
            r['rounding']=1;r['transfers'].pop();r['transfers'][1]['minor']=2
            step['observed'].update({'resident:1':3,'company:9':0})
        self.update_receipt(7,grant);self.update_receipt(8,use)
        self.assertEqual(self.call(self.w)[0],0)

    def test_null_on_other_input_not_normalized(self):
        self.w['steps'][1]['request']['op']['usage']=None
        self.assertEqual(self.call(self.w)[1]['reason'],'intent_changed')

    def test_publish_without_creation_rejected_even_with_matching_prefix(self):
        self.c.execute('update events set payload=replace(payload, ?, ?) where seq=5',('"ok": true','"ok": false'));self.c.commit()
        h=hashlib.sha256()
        for row in self.c.execute('select * from events where seq<=6 order by seq'):mod.prefix_update(h,row)
        self.w['prefix_sha256']=h.hexdigest()
        self.assertEqual(self.call(self.w)[1]['reason'],'unpublished_or_wrong_owner')

    def test_missing_row(self):
        self.c.execute('delete from events where seq=8');self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'truncated_window')

    def test_missing_action_not_a_positive(self):
        w=copy.deepcopy(self.w);w['end_seq']=7;w['steps'].pop();self.c.execute('delete from events where seq=8');self.c.commit()
        self.assertEqual(self.call(w)[1]['reason'],'no_verified_payout')

    def test_unwitnessed_tail(self):
        self.c.execute("insert into events values(9,0,'effects',1,'{}')");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'unwitnessed_tail')

    def test_intermediate_wrong_balance(self):
        self.w['steps'][0]['observed']['company:9']+=1
        self.assertEqual(self.call(self.w)[1]['reason'],'wallet_disagreement')

    def test_bool_is_not_money(self):
        self.w['steps'][0]['observed']['company:9']=False
        self.assertEqual(self.call(self.w)[1]['reason'],'invalid_balance')

    def test_missing_path_not_created(self):
        p=self.d/'missing';self.assertEqual(self.call(path=p)[0],1);self.assertFalse(p.exists())

    def test_hot_write_does_not_pass(self):
        # Keep a real WAL writer open: immutable reading would miss this committed update.
        self.c.execute('pragma journal_mode=wal');self.c.execute("update meta set value='bad' where key='licensing170-seal'");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'unsealed_sqlite_copy')

    def test_world_prefix_bound(self):
        self.c.execute("update events set payload=replace(payload,'0.8','0.9') where seq=6");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'prefix_mismatch')

    def test_typed_input_owner(self):
        self.w['steps'][0]['actor']=True
        code,_=self.call(self.w);self.assertNotEqual(code,0)

    def test_duplicate_json(self):
        self.c.execute("""update events set payload=replace(payload,'"schema": 2','"schema":1, "schema": 2') where seq=8""");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'duplicate_json_field')

    def test_nonobject_and_extra_event_field_reject(self):
        self.c.execute("update events set payload='[]' where seq=8");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'event_type')

    def test_invalid_witness_observation_reject(self):
        self.w['steps'][1]=None
        self.assertEqual(self.call(self.w)[1]['reason'],'invalid_observation_shape')

    def test_corrupted_metadata_seal(self):
        self.c.execute("update meta set value='00' where key='licensing170-seal'");self.c.commit()
        self.assertEqual(self.call(self.w)[1]['reason'],'unsealed_end')


if __name__=='__main__':unittest.main()
