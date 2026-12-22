from pathlib import Path
from piv_results import require_m0
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
p=Path('run')
d=dict(np.load(p/'piv_validated.npz'))
require_m0(d)
s=dict(np.load(p/'PIV统计结果.npz'))
plt.rcParams.update({'font.sans-serif':['Microsoft YaHei'],'axes.unicode_minus':False,'font.size':11})
x,y=d['x_px'],d['y_px']
a,b=np.isin(x,s['x_px']),np.isin(y,s['y_px'])
def crop(k):
    return d[k][:,b][:,:,a]
m=crop('valid_final')
np.testing.assert_array_equal(m.sum(0),s['valid_count'])
q=m.mean((1,2))
i=int(q.argmin())
scale=float(np.load(p/'calibration.npz')['scale_mm_px'])/.12
v=-crop('dy_px')*scale
fig,axs=plt.subplots(1,5,figsize=(12,6.8),layout='constrained')
lo,hi=np.percentile(v[m],[1,99])
for ax,z,title in zip(axs[:4],[v[i],np.where(m[i],v[i],np.nan),-crop('dy_filled_px')[i]*scale,-crop('dy_smooth_px')[i]*scale],['原始 V','通过全部检验','线性插值及回退','高斯平滑展示']):
    im=ax.imshow(z,interpolation='nearest',vmin=lo,vmax=hi,cmap='viridis')
    ax.set_facecolor('#e4e8ea')
    ax.set_title(title)
fig.colorbar(im,ax=axs[:4],location='bottom',shrink=.72,label='竖直速度 V（m/s） ·  色限为实测样本第 1 至 99 百分位')
axs[4].imshow(np.where(m[i],0,np.where(crop('valid_peak')[i],2,1)),cmap=ListedColormap(['#edf1f5','#2d69ad','#de5c29']),interpolation='nearest',vmin=0,vmax=2)
axs[4].set_title('剔除来源')
for ax in axs:
    ax.set_xticks([]);ax.set_yticks([])
fig.suptitle(f'最低有效率组 {i:02d}   /   {q[i]:.2%}       末图蓝色为相关计算或峰比未通过，橙色为空间检验剔除，灰色为保留',fontsize=14)
fig.savefig(p/'processing.png',dpi=180)
fig,axs=plt.subplots(1,3,figsize=(12,5.5),layout='constrained',gridspec_kw={'width_ratios':[1,1,2.5]})
for ax,title,z in zip(axs,['实测样本数','空间检验剔除次数'],[m.sum(0),(crop('valid_peak')&~m).sum(0)]):
    im=ax.imshow(z,interpolation='nearest',vmin=0,vmax=50,cmap='viridis')
    ax.axhline(34.5,color='white',ls='--',lw=1)
    ax.set_title(title);ax.set_xticks([]);ax.set_yticks([])
fig.colorbar(im,ax=axs[:2],location='bottom',shrink=.75)
ax=axs[2]
for k,t,col in [('valid_peak','峰比','#6c86ad'),('valid_final','最终实测','#08736a')]:
    ax.plot(crop(k).mean((1,2))*100,label=t,color=col,lw=1.7)
ax.set(xlabel='双帧组号',ylabel='累计有效率（%）',xlim=(0,49),ylim=(min(q)*100-4,101))
ax.legend(ncol=3,loc='lower center',fontsize=9);ax.grid(alpha=.18)
fig.suptitle('50 组测量覆盖与筛选结果    /    白色虚线上方为本次新增区域',fontsize=15)
fig.savefig(p/'coverage.png',dpi=170)
print(i,q.min(),q.max(),np.argmax(q))
