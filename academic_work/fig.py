import numpy as np, matplotlib.pyplot as plt,json,csv
from pathlib import Path
from bns.simulation import experiment as ex
from bns.storage import for_root
from bns.simulation.cache import PathGainCache
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon
from matplotlib.colors import ListedColormap
d=Path(__file__).parent;o=d/'Results'; f=o/'Figures';f.mkdir(exist_ok=True)
m=np.load(d/'maps.npz');meta=json.load(open(d/'meta.json'));mask=m['mask']
e=ex.load(Path.cwd(),meta['area'],meta['variant'],'preview',backend='cpu')
cache=PathGainCache(for_root(Path.cwd()).pathgain_cache)
bad={k:cache.get(k)[1].get('non_finite_cells_zeroed',0) for vv in meta['jobs'].values() for k in vv}
print('zeroed',sum(bad.values()),flush=True)
(d/'bad.json').write_text(json.dumps({k:v for k,v in bad.items() if v}))
bands=list(meta['inputs']);rows=list(csv.DictReader(open(o/'Experiment_Results.csv')))
plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'axes.labelcolor':'#133153','text.color':'#133153'})
geo=[Polygon(np.array(b.polygon.exterior.coords)) for b in e.buildings]
def base(ax):
 ax.add_collection(PatchCollection(geo,facecolor='#a4b3c4',edgecolor='none',zorder=2))
 ax.set(xlim=(-500,500),ylim=(-500,500),aspect='equal',xticks=[],yticks=[])
 for s in ax.spines.values():s.set_visible(False)
 ax.set_facecolor('#eef2f5')
def save(name):
 plt.savefig(f/(name+'.png'),dpi=220,bbox_inches='tight',pad_inches=.08,facecolor='white');plt.close()
def cell(ax,sid,kind='cover',n=1):
 base(ax);a=m[f'{sid}_growth_{n}_-10_{kind}']
 kw=dict(cmap=ListedColormap(['#cd4117','#006e82']),vmin=0,vmax=1) if kind=='cover' else dict(cmap='viridis',vmin=-10,vmax=30)
 im=ax.imshow(np.ma.masked_where(~mask,a),origin='lower',extent=(-500,500,-500,500),interpolation='nearest',**kw)
 for s in meta['sites'][:n]:ax.scatter(s['x'],s['y'],marker='*',s=155,c='#ffce32',edgecolors='black',zorder=3)
 return im
fig,ax=plt.subplots(figsize=(4,4));cell(ax,'nr_28000');save('28GHz')
fig,ax=plt.subplots(figsize=(6,6));base(ax)
for i,s in enumerate(meta['sites']):
 ax.scatter(s['x'],s['y'],color='#9c350d',zorder=4);ax.annotate(str(i+1),(s['x'],s['y']),xytext=(4,3),textcoords='offset points',weight='bold')
ax.set(xticks=[-500,0,500],yticks=[-500,0,500],xlabel='East (m)',ylabel='North (m)',title='Tahrir Square and Bab Al-Sharqi | Seven evaluated rooftops')
fig.text(.5,-.04,'Footprints © OpenStreetMap contributors (ODbL) and 3D-GloBFP',ha='center',fontsize=9);save('District')
for kind in ['cover','sinr']:
 fig,axs=plt.subplots(2,5,figsize=(15,6.8))
 for j,b in enumerate(bands):
  for k,num in enumerate([1,7]):
   ax=axs[k,j];im=cell(ax,b,kind,num);a=next(r for r in rows if r['case']=='growth' and r['band']==b and int(r['sites'])==num)
   ax.set_title(f"{float(a['GHz']):g} GHz   {float(a['coverage_pct']):.2f}%" if kind=='cover' else f"{float(a['GHz']):g} GHz")
   if j==0:ax.set_ylabel(f'{num} site'+('s' if k else ''))
 fig.subplots_adjust(wspace=.06,hspace=.12)
 if kind=='sinr':fig.colorbar(im,ax=axs,shrink=.7,label='SINR (dB, clipped at limits)')
 fig.text(.5,.025,('Teal ≥ −10 dB   ·   Orange < −10 dB   ·   ' if kind=='cover' else '')+'Grey excluded   ·   Stars mark sites   ·   North up   ·   1 km per side   ·   © OpenStreetMap contributors and 3D-GloBFP',ha='center')
 save(kind)
fig,axs=plt.subplots(2,2,figsize=(11,7.5))
for ax,(col,label) in zip(axs.flat,[('coverage_pct','Coverage at −10 dB (%)'),('SINR_dB','Median SINR (dB)'),('Mbps','Median bound (Mbit/s)'),('Mbps_p05','Fifth percentile (Mbit/s)')]):
 for b,clr,mark in zip(bands,['#245280','#b33917','#69358d','#008374','#a46b0c'],'os^Dv'):
  rr=[v for v in rows if v['case']=='growth' and v['band']==b]
  ax.plot(range(1,8),[float(v[col]) for v in rr],marker=mark,c=clr,label=rr[0]['GHz']+' GHz',alpha=.85)
 ax.grid(alpha=.15);ax.set(ylabel=label,xlabel='Sites per km²',xticks=range(1,8))
fig.legend(*axs[0,0].get_legend_handles_labels(),loc='upper center',ncol=5);fig.tight_layout(rect=(0,0,1,.94));save('Densification')

