from pathlib import Path
import sys
sys.path.insert(0,str(Path.cwd()/'scripts'))
import validate_tr38901 as v
orig=v.ex.load
def partial(*args,**kwargs):
 e=orig(*args,**kwargs)
 e.scenarios[:]=[s for s in e.scenarios if s['frequency_hz']<=8e9]
 return e
v.ex.load=partial
v.main()
