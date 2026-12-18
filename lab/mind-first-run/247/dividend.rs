// Isolate share allocation by holding all staged inputs including PRNG fixed.
// A paired owner-only call supplies the actual distributable pool (no guess from rounded profits).
use aiworld_core::{business::month,pack::Pack,rng::Rng,time::SimTime,world::{Business,World}};
use std::{collections::BTreeMap,path::Path};
fn main(){
    let p=Pack::load(Path::new(&std::env::args().nth(1).unwrap())).unwrap();
    let b=Business{id:7,name:"Three neighbors".into(),archetype:"consulting".into(),pitch:"".into(),owner:3,city:"kyiv".into(),district:"podilskyi".into(),founded:SimTime::from_ymd(2017,3,15),cash_minor:49_000_000,fit:0.86,target_staff:2,wage_minor:1_000_000,employees:BTreeMap::new(),stakes:BTreeMap::new(),reputation:66.,marketing:0.,open:true,closed:None,revenue_last:0,profit_last:0,months_loss:0,funding_ask:None,products:vec![],sales_month:0,float_pct:0.};
    let w=World::default();let time=SimTime::from_ymd(2019,10,5);
    println!("seed,profit,pool,id1,id2,owner3,exp1,exp2,exp3");
    for seed in 247000..247128 {
        let get=|f:&Business|month(&p,&w,f,time,&mut Rng::keyed(seed,&[7]));
        let a=get(&b);let pool:i64=a.dividends.iter().map(|x|x.1).sum();
        let mut split=b.clone();split.stakes=[(1,0.375),(2,0.25)].into();
        let d=get(&split);assert_eq!((a.revenue_minor,a.costs_minor,a.profit_minor),(d.revenue_minor,d.costs_minor,d.profit_minor));
        let shares=[3,2,3];let nums=shares.map(|k| k*pool);
        let mut exp=nums.map(|v|v/8);
        let rem=pool-exp.iter().sum::<i64>();let mut idx=[0,1,2];idx.sort_by_key(|&i|(-(nums[i]%8),i));
        for &i in &idx[..rem as usize]{exp[i]+=1;}
        let mut got=[0;3];for (id,v) in d.dividends{assert!((1..=3).contains(&id));got[(id-1)as usize]+=v;}
        println!("{seed},{},{pool},{},{},{},{},{},{}",a.profit_minor,got[0],got[1],got[2],exp[0],exp[1],exp[2]);
    }
}
