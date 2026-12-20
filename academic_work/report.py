import csv,json,numpy as np,shutil,hashlib,zipfile
from pathlib import Path
from bns.storage import for_root
d=Path(__file__).parent;o=d/'Results';a=o/'Evidence';a.mkdir(exist_ok=True)
m=np.load(d/'maps.npz');meta=json.load(open(d/'meta.json'));mask=m['mask']
def read(p):return json.loads(p.read_text(encoding='utf8'))
def log(s):return Path((d/(s+'.log')).read_text().splitlines()[-1].split('OUTPUT ')[-1])
def copy(p,folder=a):
 folder.mkdir(exist_ok=True,parents=True);shutil.copy2(p,folder/p.name)
for k in ['fresh','retry','partial','plan']:
 p=log(k)
 for name in ['manifest.json','summary.json','selection_history.csv','candidates.geojson','cells.csv']:
  if (p/name).exists():copy(p/name,a/k)
for name in ['pathloss_UMa.png','pathloss_UMi.png','los_probability.png']:copy(log('retry')/name,o/'Figures')
for name in ['study.py','check.py','subsets.py','maps.npz','seed2.npz','low.npz','high.npz','radio_check.csv','radio.m','inputs.mat','partial.py']:copy(d/name)
for name in ['simulation','scenarios','radio_system','site_rule','height_models','atmosphere','research_baseline']:copy(Path('configs')/(name+'.yaml'),a/'configuration')
scene=for_root(Path.cwd()).scenes/meta['area']/meta['variant']
for name in ['scene_meta.json','quality_report.json','quality_report.md']:copy(scene/name)
def table(names,rows):
 return '| '+' | '.join(names)+' |\n|'+'---|'*len(names)+'\n'+'\n'.join('| '+' | '.join(map(str,row))+' |' for row in rows)+'\n'
rows=list(csv.DictReader(open(o/'Experiment_Results.csv')))
bands=list(meta['inputs']);ghz={r['band']:float(r['GHz']) for r in rows}
def lookup(tag,b,n=1,t=-10):
 return next(r for r in rows if r['band']==b and r['case']==tag and int(r['sites'])==n and int(r['threshold_dB'])==t)
def numeric(n):
 return table(['GHz','MHz','Power dBm','Interference dBm','SINR dB','Coverage %','P5 Mbit/s','Median Mbit/s','P95 Mbit/s','bit/s/Hz'],[[ghz[b],int(float(r['MHz'])),*[f'{float(r[k]):.2f}' for k in ['power_dBm','interference_dBm','SINR_dB','coverage_pct','Mbps_p05','Mbps','Mbps_p95','bps_Hz']]] for b in bands for r in [lookup('growth',b,n)]])
s="""# Coverage and data rate of 4G, 5G and candidate 6G in Baghdad

## Scope and main finding

This preliminary ray-tracing study covers Tahrir Square and Bab Al-Sharqi. One three-sector rooftop met the 95% outdoor-cell target in each band at −10 dB SINR. The result is highly sensitive to the definition of service. At a 0 dB threshold, even the best evaluated 28 GHz combination covered only 94.81%. These are simulations of a specific geometry and traffic assumption. They cannot determine the number of sites an operator should deploy.

## Study design

The 1 km × 1 km receiver square is centred on 33.3280° N, 44.4085° E, with a 150 m scene margin. Local x points east and y points north. The 26 November 2026 OpenStreetMap snapshot [3] was supplemented by 1,327 footprints from 3D-GloBFP [4]. Of 2,521 buildings, 10 have explicit OSM heights, four use storey information and 2,507 (99.4%) use synthetic heights with seed 42. None of the 81 required field observations was complete. The scene report records 2,156 merged solids, 33,999 triangles, no non-manifold edges and no degenerate triangles. These checks assess mesh integrity, not geographic accuracy.

Receivers are 1.5 m above ground. The 40 × 40 grid uses 25 m cells. Any contact with a building footprint excludes the entire cell. Only 405 of 1,600 cells remain (0.253125 km²). Coverage is the unweighted fraction of these 405 cells passing the SINR threshold. This mask favours open space and includes no pedestrian, road, water or population weighting. It can exclude narrow streets. The results do not measure service over the entire district.

The rooftop rule requires height ≥12 m, area ≥100 m² and 125 m spacing. The seven tallest of 30 eligible candidates were retained to bound CPU work. This restriction favours high sites. Sectors face 0°, 120° and 240° clockwise from north with 10° mechanical downtilt, 3 m above each roof and a nominal 1 m edge inset. The common reference site is OSM way 919688856 (55 m roof, 58 m antenna elevation, centre at 33.326817° N, 44.406589° E). The manifest records individual sector coordinates. The two candidate bands are exploratory scenarios within the broader IMT-2030 research context [1].

The simulation used a vertically polarized directional TR 38.901 pattern [2], 46 dBm total conducted power per sector and no second gain term. The traced pattern contains its 8 dBi peak gain. Receiver gain is 0 dBi. Clear-sky gas attenuation [6] is included without rain. Buildings use a common concrete material. The CPU radio maps [5] use 100 million launched samples per sector job, seed 1, direct paths, specular reflection, diffraction and maximum interaction depth two. No transmission through buildings, diffuse scattering or separate edge-diffraction option was enabled. The seven-site run used 90 existing keyed CPU maps and 15 freshly traced maps. The radio calculations and site searches were rerun. All 105 path-gain inputs passed cache integrity checks with no non-finite replacements detected.

The strongest sector supplies signal S. Power is integrated over its channel, not RSRP and not the sum of all sectors. Interference I is the linear sum of all other co-channel sector powers, including the two on the serving roof. With reuse one and activity α, SINR = S/(αI + kTB·10^(NF/10)), with T = 290 K, NF = 9 dB and baseline α = 1. The rate bound is B log₂(1 + SINR) bit/s for linear SINR. Spectral efficiency is the bound divided by bandwidth. This assumes one user occupying the full carrier without scheduling, protocol overhead, coding limits or resource sharing. It is not measured throughput. All percentiles include every outdoor cell, including those below threshold. P5 describes the lower tail, not a geographical cell boundary. Power, interference, SINR and efficiency below are spatial medians.

## A. Common rooftop

"""+numeric(1)+"""
The 400 MHz cases isolate frequency more directly than the cross-generation comparison. Median serving power fell from −50.84 dBm at 8 GHz to −61.75 dBm at 28 GHz. The 8 GHz rate advantage over LTE also reflects twenty times the bandwidth. It cannot be attributed to a protocol improvement.

## B. Densification at full load

The fixed growth sequence activates roofs 1 through n in height order. Site count equals sites per gross km². The table shows the seven-site endpoint. The CSV and Figures/Densification.png contain the intermediate cases.

"""+numeric(7)+"""
At 28 GHz, coverage rose from 99.01% to 99.51% and then 100% with one, two and three sites. By seven sites, P5 had fallen from 391.66 to 238.23 Mbit/s. At 3.5 GHz, median interference rose from −62.38 to −46.65 dBm, while median serving power rose by only 2.29 dB. Median SINR fell from 17.96 to 3.01 dB. The calculation does not estimate aggregate spatial capacity or load balancing.

## C. Planning and threshold sensitivity

The existing greedy algorithm ranks additions by coverage after recalculating interference and prunes redundant sites. The target remains 95%. An independent enumeration of all 127 non-empty subsets per band checks feasibility within the seven-roof pool. The following entries are maximum coverage percentages across subsets. A failed target is not a requirement for a particular additional site count.

"""
sub=list(csv.DictReader(open(o/'Subsets.csv')))
s+=table(['GHz','Smallest feasible count at −10 dB','Best at −10 dB (%)','0 dB (%)','+5 dB (%)','+10 dB (%)'],[[ghz[b],min(int(r['sites']) for r in sub if r['band']==b and float(r['minus10'])>=95),*[f"{max(float(r[k]) for r in sub if r['band']==b):.2f}" for k in ('minus10','zero','plus5','plus10')]] for b in bands])
s+="""
The greedy plan stopped at roof 1 in every baseline case. More than one rooftop may tie. With three sectors and negligible noise, each interfering sector is no stronger than S. The interference-only ratio is therefore at least 1/2 (−3.01 dB) at full load. Noise can lower SINR below that value. This explains why −10 dB has limited power to discriminate between single-site plans. No approved received-power cutoff was available. The 0, +5 and +10 dB thresholds are exploratory stress tests. No tested subset met 95% at +5 dB or +10 dB. There is no claim of global optimality.

## D. Reuse and gaps

Both simulated 5G reference networks selected roof 1. These are hypothetical sites, not an inventory of deployed Iraqi infrastructure. Reusing either plan matched independent candidate planning at −10 dB without an additional roof. Uncovered cell centres in metres relative to the study centre follow.

"""
for b in bands[3:]:
 yy,xx=np.where(mask&~m[b+'_growth_1_-10_cover'])
 s+=f"- {ghz[b]:g} GHz — "+', '.join(f"({m['x'][x]}, {m['y'][y]})" for y,x in zip(yy,xx))+' m.\n'
s+="""
At +5 dB, the 3.5 GHz planner returned roof 5 and the 28 GHz planner returned roof 1. Neither donor plan met that stricter target. Reusing roof 5 covered 54.32% at 8 GHz and 38.77% at 15 GHz. Reusing roof 1 covered 81.48% and 80.25%. Independent planning gave 82.22% on roof 2 and 80.25% on roof 1. No additional combination in the tested pool closed the gap. Other locations, interference coordination and antenna changes require separate tests.

## E. Validation and sensitivity

### Numerical stability and building heights

At 3.5 GHz on roof 1, the seed-2 repeat kept the launch lattice and varied diffraction sampling. The absolute change in best-sector power had a median of 0.011 dB and a 95th percentile of 0.386 dB. This does not test finer spatial resolution or convergence with ray count. The approved 10 m, one-billion-sample profile lacks final-scene convergence evidence. These 25 m results remain preliminary.

"""
sens=[]
for t in ['low','baseline','high','seed2']:
 if t=='baseline':rx,sn,rate=[m['nr_3500_growth_1_-10_'+i] for i in ['power','sinr','rate']]
 else:
  z=np.load(d/(t+'.npz'));assert np.array_equal(z['mask'],mask) and z['z']==58
  rx,sn,rate=[z[i] for i in ['rx','sinr','rate']]
 sens.append([t,*[f'{np.median(v[mask]):.3f}' for v in (rx,sn,rate/1e6)],f'{100*np.mean(sn[mask]>=-10):.2f}'])
s+=table(['3.5 GHz case','Power dBm','SINR dB','Median Mbit/s','Coverage %'],sens)
s+="""
Low and high variants shift the synthetic floor distribution towards class minima and maxima using the same footprint-specific random draws. They preserve the surveyed geometry assumptions and the reference roof. This sensitivity applies to one roof and band only. At seven sites and 3.5 GHz, reducing interference activity from 100% to 50% and 25% raised median SINR from 3.01 to 6.02 and 9.03 dB. Activity scales interference only.

### Comparison with TR 38.901 [2]

Separate isotropic transmitters at the district centre used 25 m urban macro (UMa) and 10 m urban micro (UMi) heights. Direct-only gain divided by cell-averaged free-space gain determines line of sight (LOS) at ≥0.9 and NLOS at zero. Mixed cells and unreached points are excluded from error statistics. UMi had 19 unreached cells per band. UMa had none. Bias is traced minus reference path loss. Negative bias means the trace predicts less loss.

"""
v=read(log('retry')/'summary.json')
s+=table(['Model','GHz','LOS n','LOS bias dB','LOS RMSE dB','NLOS n','NLOS bias dB','NLOS RMSE dB','Mixed n'],[[model,ghz[b],*[x for cl in ['LOS','NLOS'] for x in [q[cl]['n'],round(q[cl]['mean_db'],2),round(q[cl]['rmse_db'],2)]],q['mixed_cells_excluded']] for model,info in v.items() for b,q in info['bands'].items()])
s+="""
The UMa NLOS bias ranged from −18.1 to −12.9 dB. Generic statistical street models and cell-averaged deterministic rays describe different environments. Synthetic heights and the UMi assumption of a transmitter below surrounding rooftops further limit comparison. The discrepancy warrants field calibration.

### MATLAB cross-check

Independent recomputation from linear sector gains for one and seven sites across all bands gave a maximum absolute per-cell rate difference of %.3g Mbit/s. This measures arithmetic agreement only.

A second comparison used MATLAB shooting and bouncing rays, concrete surfaces, up to two reflections and one diffraction. It compared isotropic point receivers at cell centres with cell-averaged radio maps. The criterion is median absolute LOS path-loss difference ≤2 dB. RMSE and NLOS are separate. The smaller sample extends the check to 8 GHz. Samples overlap and are not pooled. Differences below use matched, reached points.
\n"""%np.loadtxt(d/'radio_check.csv',delimiter=',')[:,-1].max()
checks=[]
for f in sorted(d.glob('uma*')):
 if not (f/'comparison.json').exists():continue
 for name in ['comparison.json','case.json','matlab_results.csv','receivers.csv','run_case.m','scene.stl']:copy(f/name,a/f.name)
 spec=read(f/'case.json');rx={r['id']:r for r in csv.DictReader(open(f/'receivers.csv').readlines()[1:])}
 for b,hz in zip(spec['bands'],spec['frequencies_hz']):
  for cl in ['1','0']:
   delta=[float(r['matlab_pathloss_db'])-float(rx[r['id']]['sionna_pathloss_db_'+b]) for r in csv.DictReader(open(f/'matlab_results.csv')) if float(r['frequency_hz'])==hz and rx[r['id']]['los']==cl and r['matlab_pathloss_db'] not in ('','NaN')]
   val=np.median(np.abs(delta))
   checks.append([len(rx),ghz[b],'LOS' if cl=='1' else 'NLOS',len(delta),round(val,3),round(np.sqrt(np.mean(np.square(delta))),3),('met' if val<=2 else 'missed') if cl=='1' else '—'])
s+=table(['Sample size','GHz','Class','Matched','Median absolute dB','RMSE dB','LOS criterion'],checks)
s+="""
Agreement at selected points does not validate the rooftop results. Neither comparison replaces field measurements. Priorities for Iraq are to survey roof heights and site locations, measure representative streets, repeat the analysis on a converged grid, and assess arrays, indoor service and traffic before considering deployment.

## Reproduction and evidence

Experiment_Results.csv contains the fixed growth series, activity cases, greedy plans and both reuse strategies. Unsuffixed performance columns are medians. A plan row records the selected set even when it misses 95%. Subsets.csv reports percentages for all combinations. The manifest stores scenario parameters, sector positions, job keys and SHA-256 checksums. Evidence/fresh contains the seven-roof planner record. Evidence/retry contains the complete five-band propagation comparison. Evidence/partial is the earlier three-band subset used for the small MATLAB sample. Evidence/plan contains the six-roof cache check. The numeric inputs and MATLAB outputs are included for audit. The scientific references are in References.md.
"""
(o/'Scientific_Results.md').write_text(s.replace('surveyed geometry assumptions','footprints'),encoding='utf8')
meta.update(status='Preliminary synthetic-height simulation',date='2026-12-14',location=[33.328,44.4085],profile='preview',grid_m=25,receiver_m=1.5,box_m=[1000,1000],margin_m=150,backend='cpu',rays_per_sector=100000000,seed=1,height_seed=42,target=.95,thresholds_dB=[-10,0,5,10],loads=[1,.5,.25],plan_indices='zero-based, key is scenario ID followed by threshold in dB',baseline_jobs=dict(cached=90,new=15,nonfinite_replacements=read(d/'bad.json')),sensitivity=sens,external_comparison=checks,commands=['python scripts/plan_sites.py --area '+meta['area']+' --max-candidates 7 --backend cpu','python scripts/validate_tr38901.py --area '+meta['area']+' --variant '+meta['variant']+' --profile preview','python Evidence/check.py 7','python Evidence/check.py 7 sensitivity','python Evidence/subsets.py'],instructions='Use the original simulator environment and matching district scene from the project root. Copy Evidence to a fresh working directory before replay. Run radio.m with inputs.mat in the working directory. Radio check columns are scenario index in inputs order starting at one, sites, coverage percent, median SINR dB, median Mbit/s, maximum absolute difference Mbit/s. Each MATLAB propagation folder is a self-contained case. Preserve originals and rerun in copies.')
meta['sha256']={p.relative_to(o).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in o.rglob('*') if p.is_file() and p.name!='Experiment_Manifest.json'}
(o/'Experiment_Manifest.json').write_text(json.dumps(meta,indent=2,allow_nan=False),encoding='utf8')
print(checks)


