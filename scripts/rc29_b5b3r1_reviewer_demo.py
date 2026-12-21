"""Offline, synthetic demonstration of the actual production T01 and cycle functions.
Never reads private files or calls a model. The proposed action and label roster are fixtures.
"""
from pathlib import Path
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b5_tasks import screen
from engine.p7b5b_orchestrator import execute
from engine.p7b5b2_cycle import initial,continue_cycle

def demo():
    labels={'peach':'DEMO','crump':'DEMO_CHERRY','vanderzande':'DEMO_APPLE'}
    rows=[('DEMO_A','Prunus persica','SSC',12,'demo_unit',2020,'demo',None,'observed','DEMO'),('DEMO_B','Prunus persica','SSC',16,'demo_unit',2020,'demo',None,'observed','DEMO'),('DEMO_B','Prunus avium','SSC',99,'demo_unit',2020,'demo',None,'observed','DEMO_CHERRY')]
    grant={'phenotype_source':None,'phenotype_license':None,'phenotype_pin':None,'db':'DEMO_ONLY','genotype_lookup_allowed':True}
    proposal={'action':'CHECK_GENOTYPE','literature_ids':[]}
    def run(*a,scope,direction,threshold,db=None):
        result=screen(rows,scope,direction,threshold,labels)
        if db is not None:result['genotype_candidate_matching']=[{'dataset':'DEMO_ROSTER','candidate_matches':{'DEMO_B':'EXACT_SOURCE_LABEL_CANDIDATE'}}]
        return result
    def runner(t,g):return execute(t,g,runner=run)
    cases=[]
    for threshold in (15,20):
        task={'task':'T01_SOURCE_SCOPED_MATERIAL_SCREEN','scope':['Prunus persica','DEMO','SSC','demo_unit',2020,'demo',None,'observed'],'direction':'at_least','threshold':threshold,'lookup_genotype':True}
        r=continue_cycle(task,grant,initial(task,grant,runner=runner),proposal,runner=runner)
        cases.append({'threshold':threshold,'candidates':[x['accession'] for x in r['final']['result']['candidates']],'followup':r['followup'],'decision':r['final']['decision']['state']})
    assert cases[0]['candidates']==['DEMO_B'] and cases[0]['followup']=='GENOTYPE_LOOKUP_EXECUTED'
    assert not cases[1]['candidates'] and cases[1]['followup']=='NO_CANDIDATES'
    return {'mode':'SYNTHETIC_REVIEWER_DEMO_ACTUAL_ALGORITHMS','data':'synthetic','model_proposal':'fixture','genotype_roster':'fixture','real_provider':False,'real_dataset':False,'scientific_acceptance':0,'cases':cases}
if __name__=='__main__':print(json.dumps(demo(),ensure_ascii=False,indent=2))
