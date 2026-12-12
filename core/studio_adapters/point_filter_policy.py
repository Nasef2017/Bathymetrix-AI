"""Requested optional screening; mandatory input/domain checks remain separate."""
from .point_quality import POLICY,PointQuality
DISABLED_POLICY='no-huber-point-filter-v1'
def policy(data):
    value=data.get('point_data_filter',True)
    if not isinstance(value,bool):raise ValueError('point_data_filter must be a boolean')
    return POLICY if value else DISABLED_POLICY

def unscreened(count):
    import numpy as np
    missing=np.full(count,np.nan)
    return PointQuality(np.ones(count,dtype=bool),np.full(count,'filter_disabled',dtype='U40'),missing,missing.copy(),missing.copy(),np.zeros(count,dtype=bool),None)
