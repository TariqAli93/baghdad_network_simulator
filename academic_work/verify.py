from pathlib import Path
import json,hashlib,zipfile,csv,xml.etree.ElementTree as ET
import numpy as np
d=Path(__file__).parent;o=d/'Results'
meta=json.load(open(o/'Experiment_Manifest.json'))
for rel,h in meta['sha256'].items():assert hashlib.sha256((o/rel).read_bytes()).hexdigest()==h
orig=zipfile.ZipFile(d/'template.pptx');z=zipfile.ZipFile(o/'Presentation_Final.pptx')
def lines(p,i):return [n.text for n in ET.fromstring(p.read('ppt/slides/slide%d.xml'%i)).iter() if n.tag.endswith('}t') and n.text]
assert all(t in lines(z,1) for t in lines(orig,1) if 'عنوان' not in t)
assert {hashlib.sha256(orig.read(k)).hexdigest() for k in orig.namelist() if k.startswith('ppt/media/')}<={hashlib.sha256(z.read(k)).hexdigest() for k in z.namelist() if k.startswith('ppt/media/')}
s7=' '.join(lines(z,7));s8=' '.join(lines(z,8))
m=np.load(d/'maps.npz');k=m['mask'];assert k.sum()==405
results=json.load(open(o/'Evidence/fresh/summary.json'))['results']
assert len(list(csv.DictReader(open(o/'Subsets.csv'))))==635
for b in meta['inputs']:
 sn=m[b+'_growth_1_-10_sinr'][k];rates=m[b+'_growth_1_-10_rate'][k]/1e6
 r=results[b]
 assert r['selected']==['site-001'] and np.isclose(r['coverage_after'][0],(sn>=-10).mean())
 assert np.isclose(r['final']['rate_p5_bps']/1e6,np.percentile(rates,5))
 for t in [f'{100*np.mean(sn>=-10):.2f}',f'{np.median(rates):,.1f}',f'{np.percentile(rates,5):.1f}']:assert t in s7,t
 if b.startswith('c6g'):assert np.sum(sn<-10)==(1 if '8000' in b else 3)
 if b=='nr_28000':assert np.sum(sn<-10)==4 and f'{100*np.mean(sn>=0):.2f}%' in s7
 if b in ('nr_28000','c6g_8000'):assert f'{np.median(rates):,.0f}' in s8
for n in [1,7]:assert f"{np.median(m[f'nr_3500_growth_{n}_-10_sinr'][k]):.2f}" in s8
for name,folder in [('Figures',o/'Figures'),('Baghdad_Research',o)]:
 with zipfile.ZipFile(d/(name+'.zip'),'w',zipfile.ZIP_DEFLATED) as archive:
  for p in folder.rglob('*'):
   if p.is_file():archive.write(p,p.relative_to(o))
 with zipfile.ZipFile(d/(name+'.zip')) as archive:assert archive.testzip() is None
print('All checks passed',len(meta['sha256']))
