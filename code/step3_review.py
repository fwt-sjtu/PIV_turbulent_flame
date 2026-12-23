"""Run from package root with M0 results. Keep whole-image masks for C."""
from pathlib import Path
import csv,sys
import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.interpolate import RegularGridInterpolator
from piv_analysis import read_npz,save_npz
from piv_results import require_m0, EVALUATION_ROI, summarize_fields,save_results,plot_results,roi_selection
from piv_postprocess import normalized_median_mask,fill_frame,validate_vectors
from check_integration import check

out=Path('run')
roi=EVALUATION_ROI
old=(1800,1300,3304,3900)
stages=['valid_piv','valid_peak','valid_nmt','valid_final']
def table(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def prepare():
    raw=read_npz(out/'piv_raw.npz')
    assert np.array_equal(raw['pair_ids'],np.arange(50))
    assert float(raw['predictor_peak_ratio']) in (1.1, 1.3)
    data=validate_vectors(raw,1.3,2.)
    save_npz(out/'piv_validated.npz',data)
    scale=float(read_npz(out/'calibration.npz')['scale_mm_px'])
    fields,summary=summarize_fields(data,scale,roi)
    save_results(fields,summary,out)
    check(out)
    plot_results(fields,summary,out)

def mad_diagnostic():
    from piv_postprocess import temporal_mask
    d=read_npz(out/'piv_validated.npz')
    require_m0(d)
    n=d['valid_nmt']
    flags=n & ~temporal_mask(d['dx_px'],d['dy_px'],n)
    save_npz(out/'mad_diagnostic.npz',dict(mad4_flag=flags,pair_ids=d['pair_ids'],
             x_px=d['x_px'],y_px=d['y_px']))


def audit():
    d=read_npz(out/'piv_validated.npz')
    require_m0(d)
    scale=float(read_npz(out/'calibration.npz')['scale_mm_px'])
    x,y=d['x_px'],d['y_px']
    X,Y=np.meshgrid(x,y)
    def region(rect):
        sy,sx=roi_selection(x,y,rect)
        return sy[:,None]&sx[None,:]
    r=region(roi)
    dx,dy=d['dx_px'],d['dy_px']
    final=d['valid_final']
    assert not (final&d['is_filled']).any()
    cnt=final.sum(0)
    save_npz(out/'measurement_masks.npz',{**{k:d[k] for k in stages+['pair_ids','x_px','y_px','is_filled','is_nearest']},
        'roi_xyxy':roi,'roi_mask':r,'valid_count':cnt})
    table('low_count.csv',[dict(x_px=X[j,i],y_px=Y[j,i],measured=cnt[j,i],filled=d['is_filled'][:,j,i].sum())
        for j,i in zip(*np.where(r&(cnt<25)))])
    table('pairs.csv',[dict(pair=i,points=r.sum(),**{k:d[k][i,r].sum() for k in stages+['is_filled','is_nearest']})
        for i in range(50)])
    rows=[]
    for tag,rect in [('old',old),('new',roi),('added',(1800,192,3304,1300))]:
        area=region(rect)
        rows.append(dict(region=tag,points=area.sum(),total=50*area.sum(),
            **{k:d[k][:,area].sum() for k in stages+['is_filled','is_nearest']},
            ge1=(cnt[area]>=1).sum(),ge2=(cnt[area]>=2).sum(),ge10=(cnt[area]>=10).sum(),
            ge25=(cnt[area]>=25).sum(),median=np.median(cnt[area])))
    table('regions.csv',rows)
    errors={}
    rng=np.random.default_rng(2026)
    for i,m in enumerate(final):
        ids=np.flatnonzero(m&r)
        keep=m.copy()
        keep.flat[rng.choice(ids,len(ids)//10,replace=False)]=False
        test=m&~keep
        z=np.stack([dx[i],dy[i]],axis=-1)
        for linear in (False,True):
            filled,_=fill_frame(z,keep,linear)
            for s in (0.,.8,1.2):
                est=gaussian_filter(filled,(s,s,0)) if s else filled
                errors.setdefault((linear,s),[]).extend(np.linalg.norm(est[test]-z[test],axis=1))
    table('holdout.csv',[dict(method='linear+nearest' if l else 'nearest',sigma=s,n=len(e),
        rmse_px=np.sqrt(np.mean(np.square(e))),median_px=np.median(e)) for (l,s),e in errors.items()])

def compare(use_reverse=True):
    d=read_npz(out/'piv_validated.npz')
    require_m0(d)
    scale=float(read_npz(out/'calibration.npz')['scale_mm_px'])
    x,y=d['x_px'],d['y_px']
    X,Y=np.meshgrid(x,y)
    sy,sx=roi_selection(x,y,roi)
    r=sy[:,None]&sx[None,:]
    dx,dy=d['dx_px'],d['dy_px']
    e=np.full(dx.shape,np.nan)
    for i in (range(50) if use_reverse else []):
        b=read_npz(Path('rev')/f'{i}.npz')
        if int(b["pair_id"]) != i:
            raise ValueError("Reverse pair index mismatch")
        for key in ("x_px","y_px","coarse_window","coarse_step","fine_window","fine_step","predictor_peak_ratio"):
            np.testing.assert_array_equal(b[key],d[key],err_msg=f"reverse pair {i}: {key}")
        z=np.stack([b['dx_px'],b['dy_px']],axis=-1)
        z[~b['valid_piv']]=np.nan
        interp=RegularGridInterpolator((y,x),z,bounds_error=False,fill_value=np.nan)
        back=interp((Y+dy[i],X+dx[i]))
        e[i]=np.hypot(dx[i]+back[...,0],dy[i]+back[...,1])
    rows=[]
    for p,t in [(1.2,2),(1.3,2),(1.4,2),(1.5,2),(1.3,1.5),(1.3,2.5)]:
        peak=d['valid_piv']&np.isfinite(dx)&np.isfinite(dy)&np.isfinite(d['peak_ratio'])&(d['peak_ratio']>=p)
        m=np.stack([normalized_median_mask(u,v,g,t) for u,v,g in zip(dx,dy,peak)])
        if (p,t)==(1.3,2):
            np.testing.assert_array_equal(m,d['valid_final'])
        f,summary=summarize_fields(dict(d,valid_peak=peak,valid_nmt=m,valid_final=m,
            peak_threshold=p,median_threshold=t),scale,roi)
        a=e[m&r&np.isfinite(e)]
        rows.append(dict(peak=p,nmt=t,peak_count=peak[:,r].sum(),final=m[:,r].sum(),
            fraction=m[:,r].mean(),ref=summary['参考速度_m_s'],
            **{'mean_'+key:np.nanmean(f[key]) for key in ('U','V','Urms','Vrms','k','I')},
            comparable=len(a),back_median=np.median(a) if a.size else None,
            back_p90=np.percentile(a,90) if a.size else None,over5=(a>5).sum() if a.size else None))
    table('sensitivity.csv' if use_reverse else 'thresholds.csv',rows)
    if not use_reverse:
        return
    good=d['valid_final']
    save_npz(out/'reverse_review.npz',dict(reverse_error_px=e,roi_xyxy=roi))
    table('reverse_flags.csv',[dict(pair=i,x_px=X[j,l],y_px=Y[j,l],error_px=e[i,j,l],
        peak_ratio=d['peak_ratio'][i,j,l],dx=dx[i,j,l],dy=dy[i,j,l])
        for i,j,l in zip(*np.where(good&r&(e>5)))])
    # Diagnostic only: explicitly separate the counterfactual from the released masks.
    checks=[]
    for label, sample in [('M0',good),('omit_gt5',good & ~(e>5)),('comparable_le1',good & (e<=1))]:
        f,_=summarize_fields(dict(d,valid_nmt=sample,valid_final=sample),scale,roi)
        checks.append(dict(scenario=label,measured=sample[:,r].sum(),
                           **{'mean_'+k:np.nanmean(f[k]) for k in ('V','Urms','Vrms','k','I')}))
    table('reverse_sensitivity.csv',checks)
    table('reverse_pairs.csv' ,[dict(pair=i,measured=good[i,r].sum(),
        comparable=(good[i]&r&np.isfinite(e[i])).sum(),over1=(good[i]&r&(e[i]>1)).sum(),
        over5=(good[i]&r&(e[i]>5)).sum()) for i in range(50)])
if __name__=='__main__':
    for job in sys.argv[1:]:
        {'prepare':prepare,'mad':mad_diagnostic,'audit':audit,'compare':compare,'thresholds':lambda:compare(False)}[job]()
