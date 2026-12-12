"""Shared feature/selection equations and explicit Studio research settings.

Studio intentionally omits sunglint at the user's request and fuses every
accepted period using Median only. Toolbox parameter defaults are unchanged.
"""
import inspect
import numpy as np

PROTOCOL_ID = 'studio-log18-ransac-score5-no-glint-all-median-v1'
BASE_WEIGHTS = {'R2':35., 'RMSE':30., 'wMAPE':20., 'Bias':15., 'MAE':15.}


def log_reflectance(values):
    return np.log(np.maximum(np.asarray(values, dtype=np.float64)*1000., 1e-4))


def spectral_terms(bands, roles):
    logs = {key:log_reflectance(value) for key,value in bands.items()}
    c,b,g,r,n = (roles[key] for key in ('coastal','blue','green','red','nir'))
    with np.errstate(divide='ignore', invalid='ignore'):
        ratios = (logs[b]/logs[g], logs[b]/logs[r], logs[c]/logs[g],
                  logs[g]/logs[n], logs[r]/logs[n],
                  (np.asarray(bands[g])-np.asarray(bands[n]))/(np.asarray(bands[g])+np.asarray(bands[n])))
    return logs, ratios


def feature_matrix(bands, order, roles):
    if set(bands)!=set(order):raise ValueError('Feature bands differ from the declared sensor schema')
    arrays={key:np.ma.asarray(bands[key],dtype=np.float64).filled(np.nan) for key in order}
    shape=arrays[order[0]].shape
    if any(a.shape!=shape for a in arrays.values()):raise ValueError('Feature bands are not aligned')
    valid=np.ones(shape,dtype=bool)
    for a in arrays.values():valid &= np.isfinite(a)&(a!=-9999.)
    logs,extra=spectral_terms(arrays,roles)
    values=np.stack([logs[key] for key in order]+list(extra),axis=-1)
    valid &= np.all(np.isfinite(values),axis=-1)
    values[~valid]=np.nan
    names=tuple('Log_'+key for key in order)+('Stumpf_BG','LogRatio_BR','LogRatio_CG','LogRatio_GN','LogRatio_RN','NDWI')
    return values.astype(np.float32),names,valid


def automatic_ransac_selection(X,y,*,cancelled=lambda:False):
    from sklearn.linear_model import LinearRegression,RANSACRegressor
    X,y=np.asarray(X,dtype=float),np.asarray(y,dtype=float)
    if X.ndim!=2 or y.shape!=(len(X),) or not np.isfinite(X).all() or not np.isfinite(y).all():
        raise ValueError('Finite aligned features and elevations are required')
    correlations=[];notes=[]
    for index in range(X.shape[1]):
        if cancelled():raise InterruptedError('Feature selection cancelled')
        try:
            fit=RANSACRegressor(estimator=LinearRegression(),random_state=42).fit(X[:,index:index+1],y)
            keep=fit.inlier_mask_
            score=float(np.corrcoef(X[keep,index],y[keep])[0,1]) if keep.sum()>1 else 0.
        except Exception as error:
            score=0.;notes.append(f'Feature {index}: {type(error).__name__}: {error}')
        correlations.append(score if np.isfinite(score) else 0.)
    correlations=np.asarray(correlations);absolute=np.abs(correlations);nonzero=absolute[absolute>0]
    threshold=max(.30,float(nonzero.mean()-nonzero.std())) if len(nonzero) else 0.
    selected=np.flatnonzero(absolute>=threshold)
    fallback=len(selected)==0
    if fallback:
        selected=np.arange(X.shape[1]);notes.append('Reference fallback: no feature passed; all features retained')
    return dict(indices=selected.tolist(),correlations=correlations.tolist(),threshold=threshold,
                fallback_all=fallback,notes=notes,method='Automatic-RANSAC (Robust Pearson)',
                scope='all_retained_ATL24_before_spatial_split',evaluation_role='internal model selection; preprocessing precedes the spatial split')


def spatial_groups(xy):
    from sklearn.cluster import KMeans
    from sklearn.model_selection import GroupShuffleSplit
    xy=np.asarray(xy,dtype=float)
    if xy.ndim!=2 or xy.shape[1]!=2 or not np.isfinite(xy).all() or len(np.unique(xy,axis=0))<5:
        raise ValueError('Five distinct finite projected locations are required; no random-point fallback')
    groups=KMeans(n_clusters=5,n_init=10,random_state=42).fit_predict(xy)
    if len(np.unique(groups))!=5:raise ValueError('Five usable spatial clusters are required')
    development,evaluation=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(xy,groups=groups))
    if len(evaluation)<2 or len(development)<4:raise ValueError('Insufficient points in spatial development/selection clusters')
    return groups,development,evaluation


def score_configuration():
    return dict(weights=dict(BASE_WEIGHTS),selection_strategy=0,n_rounds=20,variation_pct=.35,weight_ranges='')


def runtime_versions():
    from importlib.metadata import version,PackageNotFoundError
    result={}
    for name in ('numpy','scipy','scikit-learn','rasterio','pyproj','joblib','xgboost','lightgbm','catboost'):
        try:result[name]=version(name)
        except PackageNotFoundError:result[name]='not installed'
    return result


def research_parameter_space(name):
    from scipy.stats import randint,uniform
    spaces={
        'Linear Regression':{},
        'Random Forest':dict(n_estimators=randint(100,501),max_depth=randint(10,31)),
        'Extra Trees':dict(n_estimators=randint(100,501),max_depth=randint(10,31)),
        'Gradient Boosting':dict(n_estimators=randint(100,301),learning_rate=uniform(.05,.05)),
        'Ridge':dict(alpha=uniform(.1,.9)), 'Lasso':dict(alpha=uniform(.01,.09)),
        'ElasticNet':dict(l1_ratio=[.5]),'KNN':dict(n_neighbors=list(range(5,11))),
        'Decision Tree':dict(max_depth=list(range(5,11))),
        'MLP (Neural Net)':dict(hidden_layer_sizes=[(100,),(50,50)],max_iter=[500]),
        'Huber Regressor':dict(epsilon=[1.1,1.35,1.5]),
        'XGBoost':dict(n_estimators=randint(100,201),max_depth=randint(4,7),learning_rate=uniform(.05,.05)),
        'LightGBM':dict(n_estimators=randint(100,201),max_depth=randint(4,7),learning_rate=uniform(.05,.05)),
        'CatBoost':dict(iterations=randint(100,201),depth=randint(4,7),learning_rate=uniform(.05,.05)),
    }
    if name not in spaces:raise ValueError('Model is outside the 14-family research configuration: '+name)
    return spaces[name]


def fit_with_confidence(model,X,y,weights):
    supported='sample_weight' in inspect.signature(model.fit).parameters
    model.fit(X,y,**({'sample_weight':weights} if supported else {}))
    return supported


def tune_candidate(model,name,X,y,weights,groups,*,trials=20,cancelled=lambda:False,checkpoint=lambda unit:None,event=lambda value:None):
    from sklearn.base import clone
    from sklearn.model_selection import GroupKFold,ParameterSampler,ParameterGrid
    from sklearn.metrics import r2_score
    space=research_parameter_space(name);history=[]
    if not space:
        fitted=clone(model);weighted=fit_with_confidence(fitted,X,y,weights)
        return fitted,dict(parameters={},trials=[],trial_count=0,sample_weight_applied=weighted)
    limit=int(trials)
    if not 1<=limit<=20:raise ValueError('Research search budget must be between 1 and 20')
    if all(isinstance(v,(list,tuple)) for v in space.values()):limit=min(limit,len(ParameterGrid(space)))
    configs=list(ParameterSampler(space,n_iter=limit,random_state=42))
    folds=list(GroupKFold(n_splits=len(np.unique(groups))).split(X,y,groups=groups))
    if len(folds)!=4:raise ValueError('Research tuning requires four development clusters')
    best=None
    for number,parameters in enumerate(configs,1):
        parameters={k:v.item() if isinstance(v,np.generic) else v for k,v in parameters.items()}
        row=dict(trial=number,parameters=parameters,fold_scores=[],status='complete')
        try:
            for fold,(train,validation) in enumerate(folds,1):
                checkpoint(f'{name} trial {number}/{len(configs)} fold {fold}/{len(folds)}')
                if cancelled():raise InterruptedError('Parameter search cancelled')
                event(dict(phase='hyperparameter_fit',model=name,trial=number,trial_count=len(configs),fold=fold,fold_count=len(folds)))
                fitted=clone(model).set_params(**parameters)
                fit_with_confidence(fitted,X[train],y[train],weights[train])
                score=float(r2_score(y[validation],fitted.predict(X[validation])))
                if not np.isfinite(score):raise ValueError('Undefined grouped-CV R2')
                row['fold_scores'].append(score)
            row['mean_cv_r2']=float(np.mean(row['fold_scores']))
            if best is None or row['mean_cv_r2']>best[0]:best=(row['mean_cv_r2'],parameters)
        except InterruptedError:raise
        except Exception as error:row.update(status='failed',error=f'{type(error).__name__}: {error}')
        history.append(row)
    if best is None:raise ValueError('All spatial tuning configurations failed for '+name)
    checkpoint(name+' development refit')
    fitted=clone(model).set_params(**best[1]);weighted=fit_with_confidence(fitted,X,y,weights)
    return fitted,dict(parameters=best[1],trials=history,trial_count=len(configs),best_cv_r2=best[0],sample_weight_applied=weighted,
                       inner_cv='GroupKFold on the four development clusters',feature_selection_scope='fixed before spatial split; internal selection scores')
