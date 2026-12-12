"""One common RGB display transform; no per-channel balancing or numeric data edits."""
import numpy as np

def common_limits(data,inside=None):
    data=np.asarray(data)
    if data.ndim!=3 or data.shape[0]!=3:raise ValueError('RGB display requires three ordered channels')
    valid=np.all(np.isfinite(data),axis=0)
    if inside is not None:valid &= inside
    pair=tuple(float(v) for v in np.percentile(data[:,valid],[2,98])) if valid.any() else (0.,1.)
    return (pair,pair,pair)

def rgba(data,limits,inside=None):
    data=np.asarray(data,dtype='float32')
    valid=np.all(np.isfinite(data),axis=0)
    if inside is not None:valid &= inside
    result=np.zeros((*valid.shape,4),dtype='uint8')
    for b,(lo,hi) in enumerate(limits):
        values=np.full(valid.shape,.5,dtype='float32') if hi<=lo else np.nan_to_num((data[b]-lo)/(hi-lo),nan=0,posinf=1,neginf=0)
        result[:,:,b]=(np.clip(values,0,1)*255).astype('uint8')
    result[~valid,:3]=0;result[:,:,3]=valid.astype('uint8')*255
    return result
