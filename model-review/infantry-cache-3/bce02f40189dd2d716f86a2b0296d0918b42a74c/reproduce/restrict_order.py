import numpy as np,ctypes as ct
from select3 import base
group=ct.CDLL(str(base/'overlaps.so')).group
group.argtypes=[ct.c_void_p,ct.c_int,ct.c_void_p];group.restype=None
def preserve(x,ix):
 t=np.ascontiguousarray(x[ix.reshape(-1,3)],'d');lab=np.empty(len(t),'i')
 group(t.ctypes.data,len(t),lab.ctypes.data)
 keys,counts=np.unique(lab,return_counts=True)
 groups=[np.where(lab==k)[0] for k in keys[counts>1]]
 if not groups:return lambda x:x
 def key(x):return x.view('V12').ravel()
 old=np.argsort(key(ix),kind='stable')
 def fix(idx):
  order=np.empty(len(old),'i');order[old]=np.argsort(key(idx),kind='stable')
  out=idx.copy().reshape(-1,3)
  for g in groups:out[np.sort(order[g])]=ix.reshape(-1,3)[g]
  return out.ravel()
 return fix
