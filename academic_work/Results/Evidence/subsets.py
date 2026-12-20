import csv,json,itertools,numpy as np
from pathlib import Path
from bns.simulation.network import network
from bns.simulation.radio import RadioInputs
d=Path(__file__).parent
m=np.load(d/'maps.npz')
with open(d/'Results'/'Subsets.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['band','sites','roofs','minus10','zero','plus5','plus10'])
 for b,params in json.load(open(d/'meta.json'))['inputs'].items():
  g=m[b+'_g'];l=m[b+'_loss']
  for n in range(1,8):
   for s in itertools.combinations(range(7),n):
    ids=[3*i+j for i in s for j in range(3)]
    net=network(g[ids],np.repeat(np.arange(n),3),m['mask'],RadioInputs(**params),l[ids])
    w.writerow([b,n,' '.join(str(i+1) for i in s),*[100*np.mean(net.radio.sinr_db[m['mask']]>=t) for t in [-10,0,5,10]]])

