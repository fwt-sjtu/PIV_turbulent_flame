import sys, numpy as np
sys.path.insert(0,'code')
from piv_analysis import read_npz,save_npz
from pathlib import Path
from piv_postprocess import validate_vectors
from piv_results import summarize_fields,save_results
from check_integration import check
p=Path('run')
d=read_npz(p/'piv_raw.npz')
c=read_npz(p/'calibration.npz')
for ids in [[0,24],[0,10,20,30,40,49]]:
 a=Path('smoke'+str(len(ids)))
 raw={k:v[ids] if v.ndim and v.shape[0]==50 else v for k,v in d.items()}
 z=validate_vectors(raw)
 for name,obj in [('calibration',c),('piv_raw',raw),('piv_validated',z)]:save_npz(a/(name+'.npz'),obj)
 for rect in [(1800,1300,3304,3900),(1800,192,3304,3900)]:
  f,s=summarize_fields(z,float(c['scale_mm_px']),rect)
  save_results(f,s,a)
  check(a)
  print(rect,s['valid_final_fraction'])
