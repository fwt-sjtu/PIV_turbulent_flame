from concurrent.futures import ProcessPoolExecutor
def reverse(i):
 import sys,cv2
 cv2.setNumThreads(1)
 sys.path.insert(0,'code')
 from piv_analysis import read_gray,measure_pair,PIVConfig,Path,save_npz
 f=Path(f'rev/{i}.npz')
 if not f.exists():
  p=Path('../data/8bit实验图')
  save_npz(f,measure_pair(read_gray(p/f'exp_{2*i+1:03}.png'),read_gray(p/f'exp_{2*i:03}.png'),PIVConfig()))
 print(i,flush=True)
if __name__=='__main__':
 with ProcessPoolExecutor(5) as pool:list(pool.map(reverse,range(50)))
