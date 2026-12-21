"""从两套整图结果复算共同位置的实测速度。用法见 docs/COMPARISON.md。"""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from piv_analysis import read_npz
from piv_results import EVALUATION_ROI, summarize_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("other", type=Path)
    parser.add_argument("--trials", type=Path)
    args = parser.parse_args()
    out, other = args.run, args.other
    d = read_npz(out / "piv_validated.npz")
    scale = float(read_npz(out / "calibration.npz")["scale_mm_px"])
    c = json.loads((other / "camera.json").read_text(encoding="utf-8-sig"))
    b = read_npz(other / "full.npz")
    f = read_npz(other / "fields.npz")
    np.testing.assert_array_equal(d["pair_ids"], np.arange(50))
    x0,y0,x1,y1 = EVALUATION_ROI
    # 外部 col/row 以像素中心为整数，D11 以像素边界为整数。
    x,y = b["col"]+.5, b["row"]+.5
    ix,iy = np.searchsorted(d["x_px"],x),np.searchsorted(d["y_px"],y)
    np.testing.assert_array_equal(d["x_px"][ix],x)
    np.testing.assert_array_equal(d["y_px"][iy],y)
    cx,cy = c["center_px"]
    X,Y = np.meshgrid((x-.5-cx)*c["scale"],(cy-y+.5)*c["scale"])
    cols = abs(X[0])<=9
    rows = b["valid"][:,:,cols].mean(0).min(1)>=.6
    native = rows[:,None] & cols[None,:]
    zone = native & (x[None,:]>=x0) & (x[None,:]<x1) & (y[:,None]>=y0) & (y[:,None]<y1)
    np.testing.assert_allclose(X[native],f["X"].ravel())
    np.testing.assert_allclose(Y[native],f["Y"].ravel())
    np.testing.assert_array_equal(b["valid"][:,native],f["valid"].reshape(50,-1))
    for k,sign,name in [(0,1,"U"),(1,-1,"V")]:
        np.testing.assert_allclose(b["filtered"][:,native,k]*sign*c["scale"]/.12,f[name].reshape(50,-1))
    np.testing.assert_allclose(f["k"],(f["U"].var(0)+f["V"].var(0))/2)
    np.testing.assert_allclose(f["Iu"],f["U"].std(0)/f["Vmean"][abs(f["X"])<=2].mean())
    print("external",native.sum(),f["valid"].mean(),f["Vmean"].mean(),f["k"].mean(),f["Iu"].mean(),f["Uref"])
    def sample(key):
        return d[key][:,iy][:,:,ix][:,zone]
    fft = "D11" if float(d["predictor_peak_ratio"]) == 1.1 else "FFT"
    a = np.stack([sample("dx_px"),sample("dy_px")],axis=-1)
    z = b["raw"][:,zone,:2]
    va,vb = sample("valid_final"),b["valid"][:,zone]
    both = va & vb
    delta = np.linalg.norm(a[both]-z[both],axis=1)
    print("shared",zone.sum(),both.sum(),np.percentile(delta,[50,90,99]))
    with (out/"common.csv").open("w",newline="") as fp:
        w = csv.writer(fp)
        w.writerow("method samples fraction U V Urms Vrms k I_roi I_center".split())
        for label,raw,mask in [(fft,a,va),("NCC",z,vb),(fft+"_common",a,both),
                               ("NCC_common",z,both),("NCC_filtered_common",b["filtered"][:,zone],both)]:
            v = np.ma.array(raw*[1,-1]*scale/.12,mask=np.repeat(~mask[...,None],2,2))
            umean,vmean = v.mean(0).T
            ur,vr = v.std(0).T
            ok = mask.sum(0)>=2
            row = [label,mask.sum(),mask.mean(),umean[ok].mean(),vmean[ok].mean(),
                   ur[ok].mean(),vr[ok].mean(),((ur**2+vr**2)[ok]/2).mean(),
                   ur[ok].mean()/vmean[ok].mean(),ur[ok].mean()/vmean[ok&(abs(X[zone])<=2)].mean()]
            w.writerow(row)
    fields,_ = summarize_fields(d,scale)
    xx,yy = np.meshgrid(fields["x_px"]-.5-cx,cy-fields["y_px"]+.5)
    center = (abs(xx*scale)<=2)&(fields["valid_count"]>=2)
    ref = fields["V"][center].mean()
    np.savez_compressed(out/"physical.npz", X_mm=xx*scale,Y_mm=yy*scale,
                        I_center=fields["Urms"]/ref,Uref_center=ref,
                        common_xy_px=np.stack(np.meshgrid(x,y),-1)[zone], common_mask=both)
    print(fft, "center",ref,np.nanmean(fields["Urms"])/ref)
    if args.trials:
        with (out/"windows.csv").open("w",newline="") as fp:
            w=csv.writer(fp)
            w.writerow(["name","pairs","old_Q","new_Q","new_valid"])
            for name in "A128 A256 B32 B96 Cfine Ccoarse D11 D15 E256 hold_base hold_candidate".split():
                trial=read_npz(args.trials/(name+".npz"))
                ids=[4,12,20,28,36,44] if name.startswith("hold") else [0,8,16,24,32,40]
                np.testing.assert_array_equal(trial["pair_ids"],ids)
                tx,ty=np.meshgrid(trial["x_px"],trial["y_px"])
                region=(tx>=x0)&(tx<x1)&(ty>=y0)&(ty<y1)
                q=trial["valid_piv"]&(trial["peak_ratio"]>=1.3)
                w.writerow([name,str(ids),q[:,region&(ty>=1300)].mean(),q[:,region].mean(),
                            trial["valid_piv"][:,region].mean()])


if __name__ == "__main__":
    main()
