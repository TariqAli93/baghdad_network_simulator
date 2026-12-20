from pathlib import Path
import csv,json,sys,itertools,hashlib
from dataclasses import replace,asdict
import numpy as np
from bns.simulation import experiment as ex,propagation as prop
from bns.simulation.cache import PathGainCache,scene_fingerprint
from bns.simulation.network import network
from bns.optimization.greedy import greedy_sinr_site_selection
from bns.geospatial import sites
from bns.storage import for_root
root=Path.cwd()
d=Path(__file__).resolve().parent
out=d/'Results'
out.mkdir(exist_ok=True)
area='tahrir_bab_al_sharqi_study'
variant='synthetic_urban-seed42+fp_3d_globfp'
e=ex.load(root,area,variant,'preview',backend='cpu')
r=e.candidate_rule
pool=sites.rooftop_candidates(e.receiver_buildings,mast_height_m=e.mast_height_m,min_height_m=r['min_roof_height_m'],min_area_m2=r['min_roof_area_m2'],min_spacing_m=r['min_spacing_m'],categories=tuple(r['categories']))
n=int(sys.argv[1])
c=pool[:n]
st=for_root(root)
cache=PathGainCache(st.pathgain_cache)
jobs=ex.jobs_for(e,c)
print(len(pool),e.outdoor.sum(),r,c[0],flush=True)
if len(sys.argv)>2:
  for tag in ['seed2','low','high']:
    a=replace(e,config=replace(e.config,seeds=(2,))) if tag=='seed2' else ex.load(root,area,variant.replace('urban-',f'urban_{tag}-'),'preview',backend='cpu')
    roof=ex.place_sites(a,[c[0].building_id])
    print(tag,roof,flush=True)
    sc=next(s for s in a.scenarios if s['id']=='nr_3500')
    j=[j for _,j in ex.jobs_for(a,roof)['nr_3500']]
    tr=prop.compute(j,cache,work_dir=st.work_dir,threads=10,max_attempts=18,batch_size=1)
    loss=ex.gas_loss_db(a,sc,(roof[0].x,roof[0].y,roof[0].z))
    g=np.stack([tr[k.key()] for k in j])
    net=network(g,np.zeros(3,int),a.outdoor,ex.radio_inputs(a,sc),np.stack([loss]*3))
    np.savez(d/(tag+'.npz'),gain=g,rx=net.radio.rx_power_dbm,sinr=net.radio.sinr_db,mask=a.outdoor,rate=net.radio.rate_bps,keys=[k.key() for k in j],z=roof[0].z)
  quit()
rows=[]; maps={'mask':e.outdoor,'x':e.grid.x_centers,'y':e.grid.y_centers}
meta=dict(area=area,variant=variant,scene=scene_fingerprint(e.scene_dir),pool=len(pool),rule=r,sites=[dict(**asdict(s),positions=ex.sector_positions(e,s)) for s in c],jobs={},inputs={},plans={},outdoor=int(e.outdoor.sum()))
for sc in sorted(e.scenarios,key=lambda s:s["id"].startswith("c6g")):
 sid=sc['id']; jl=jobs[sid]; inp=ex.radio_inputs(e,sc)
 meta['inputs'][sid]=asdict(inp)
 meta['jobs'][sid]=[j.key() for _,j in jl]
 entries=[cache.get(j.key()) for _,j in jl]
 assert all(entries),sid
 g=np.stack([v[0] for v in entries])
 maps[sid+'_g']=g
 loss=np.stack([ex.gas_loss_db(e,sc,(c[i].x,c[i].y,c[i].z)) for i,j in jl])
 maps[sid+'_loss']=loss
 def calc(sel,th=-10,load=1):
  idx=[3*i+k for i in sorted(sel) for k in range(3)]
  return network(g[idx],np.repeat(np.arange(len(sel)),3),e.outdoor,replace(inp,coverage_threshold=th,interference_activity=load),loss[idx])
 def record(tag,sel,th=-10,load=1):
  net=calc(sel,th,load); a=net.radio; m=e.outdoor
  rate=a.rate_bps[m]/1e6
  sn=a.sinr_db[m]
  np.testing.assert_allclose(rate,sc['bandwidth_hz']/1e6*np.log2(1+10**(sn/10)),atol=1e-7)
  assert (a.covered[m]==(sn>=th)).all()
  row=dict(case=tag,band=sid,GHz=sc['frequency_hz']/1e9,MHz=sc['bandwidth_hz']/1e6,sites=len(sel),sites_per_km2=len(sel),roofs=' '.join(str(i+1) for i in sorted(sel)),threshold_dB=th,load=load,coverage_pct=100*a.covered[m].mean(),missed=int((~a.covered[m]).sum()),power_dBm=np.median(a.rx_power_dbm[m]),interference_dBm=np.median(net.interference_dbm[m]),noise_dBm=a.noise_dbm,SINR_p05_dB=np.percentile(sn,5),SINR_dB=np.median(sn),SINR_p95_dB=np.percentile(sn,95),Mbps_p05=np.percentile(rate,5),Mbps=np.median(rate),Mbps_p95=np.percentile(rate,95),bps_Hz=np.median(rate)*1e6/sc['bandwidth_hz'])
  rows.append(row)
  if tag in ('growth','plan','reuse35','reuse28'):
   for k,arr in [('sinr',a.sinr_db),('rate',a.rate_bps),('power',a.rx_power_dbm),('cover',a.covered)]:
    maps[f'{sid}_{tag}_{len(sel)}_{th}_{k}']=arr
 for size in range(1,n+1): record('growth',range(size))
 for load in [.5,.25]:record('activity',range(n),-10,load)
 for th in [-10,0,5,10]:
  fun=lambda sel:calc(sel,th).summary['coverage_fraction']
  greedy=greedy_sinr_site_selection(fun,n,.95)
  sel=greedy.selected
  record('plan',sel,th)
  meta['plans'][sid+str(th)]=list(sel)
  if sid.startswith('nr_'):continue
  if sid.startswith('c6g'):
   for ref,tag in [('nr_3500','reuse35'),('nr_28000','reuse28')]:
    if ref+str(th) in meta['plans']:record(tag,meta['plans'][ref+str(th)],th)
  if th==-10: print(rows[-1],flush=True)
with open(out/'Experiment_Results.csv','w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
np.savez_compressed(d/'maps.npz',**maps)
(d/'meta.json').write_text(json.dumps(meta,default=str,indent=2))


