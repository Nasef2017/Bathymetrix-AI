# -*- coding: utf-8 -*-
"""
In-process Studio Stage 3 execution bridge delegating all ML, filtering,
ensemble blending, median/slope cleanup, and temporal aggregation directly to
Bathymetrix-AI's authoritative core engine while preserving the Studio
saved-project contract, artifacts, PhaseObserver events, and ExecutionController.
"""
from .runtime_paths import project_path

from contextlib import ExitStack
import csv
import gc
import hashlib
import json
import os
from pathlib import Path
import time
import uuid
import joblib
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window, transform as window_transform
from scipy.ndimage import median_filter
from sklearn.base import clone
from sklearn.cluster import KMeans
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, RandomizedSearchCV

from .checkpoint import Checkpoints, Paused, PhaseObserver, activate_checkpoints
from .in_situ import is_insitu
from .point_filter_policy import policy as point_filter_policy
from .point_quality import POLICY as POINT_QC_POLICY, huber_variance_fit
from .project_input import _confidence_meets_review, _day, _sha256, inspect_project
from ..ml.scientific_protocol import (PROTOCOL_ID,feature_matrix,automatic_ransac_selection,
    spatial_groups,score_configuration,tune_candidate,fit_with_confidence,runtime_versions)


if __package__ and __package__.count(".") >= 2:
    from ..execution_control import ExecutionController, check_execution_checkpoint
    from ..ml.trainers import (
        CustomEnsembleRegressor,
        calculate_sdb_composite_score,
        get_model_and_params,
        get_model_exclusion_reason,
    )
    from ..spectral.aggregation import spatiospectral_aggregate
    from ...infrastructure.raster_io import slope_filter_depth
    from ...qgis_interface.algorithms.SDB_MasterFlow import SDBMasterOrchestrator
else:
    from core.execution_control import ExecutionController, check_execution_checkpoint
    from core.ml.trainers import (
        CustomEnsembleRegressor,
        calculate_sdb_composite_score,
        get_model_and_params,
        get_model_exclusion_reason,
    )
    from core.spectral.aggregation import spatiospectral_aggregate
    from infrastructure.raster_io import slope_filter_depth
    from qgis_interface.algorithms.SDB_MasterFlow import SDBMasterOrchestrator


class _NullFeedback:
    def __init__(self, controller=None, cancelled=lambda: False):
        self._controller = controller
        self._cancelled = cancelled

    def pushInfo(self, text):
        pass

    def pushWarning(self, text):
        pass

    def setProgress(self, val):
        pass

    def isCanceled(self):
        if self._controller is not None and self._controller.is_cancel_requested():
            return True
        return bool(self._cancelled())


def _masterflow_defaults() -> dict:
    """Retrieve default HPO / cleanup settings from SDB_MasterFlow; keep the 14 research models + 3 ensembles (no SVR, no Uncertainty-Weighted Fusion)."""
    defaults = {
        "selected_algos": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17],
        "optimizer": 0,
        "n_iterations": 10,
        "random_state": 42,
        "median_size": 3,
        "slope_threshold": 35.0,
        "feature_corr_threshold": 0.4,
    }
    try:
        alg = SDBMasterOrchestrator()
        alg.initAlgorithm()
        p_opt = alg.parameterDefinition("OPTIMIZER_METHOD")
        p_it = alg.parameterDefinition("N_ITERATIONS")
        p_rs = alg.parameterDefinition("RANDOM_STATE")
        p_ms = alg.parameterDefinition("MEDIAN_SIZE")
        p_sl = alg.parameterDefinition("SLOPE_THRESHOLD")
        if p_opt is not None:
            defaults["optimizer"] = int(p_opt.defaultValue())
        if p_it is not None:
            defaults["n_iterations"] = int(p_it.defaultValue())
        if p_rs is not None:
            defaults["random_state"] = int(p_rs.defaultValue())
        if p_ms is not None:
            defaults["median_size"] = int(p_ms.defaultValue())
        if p_sl is not None:
            defaults["slope_threshold"] = float(p_sl.defaultValue())
    except Exception:
        pass
    defaults.update(optimizer=0,n_iterations=20,random_state=42,feature_corr_threshold=.30)
    return defaults


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def _checkpoint_stop(cancelled, controller=None, unit_name="Stage 3"):
    if controller is not None:
        if hasattr(controller, "set_stage"):
            controller.set_stage(unit_name, unit_name)
        controller.checkpoint(unit_name)
    if cancelled():
        raise InterruptedError(f"{unit_name} paused/cancelled")


def _construct_features(spectral_arrays: dict, schema) -> tuple:
    """Same log/ratio feature recipe for point samples and raster prediction."""
    values,names,_valid=feature_matrix(spectral_arrays,schema.bands,schema.roles)
    return values,list(names)


def _build_grid(domain, resolution: int) -> dict:
    from affine import Affine
    import math

    west, south, east, north = domain.bounds
    west = math.floor(west / resolution) * resolution
    north = math.ceil(north / resolution) * resolution
    width = max(1, math.ceil((east - west) / resolution))
    height = max(1, math.ceil((north - south) / resolution))
    affine = Affine(resolution, 0, west, 0, -resolution, north)
    return {
        "width": int(width),
        "height": int(height),
        "transform": list(affine)[:6],
        "affine": affine,
    }


def _raster_name(path):
    text=os.fspath(path);slash=chr(92);prefix=slash*2+'?'+slash
    if os.name=='nt' and not text.startswith(prefix):
        absolute=os.path.abspath(text)
        if len(absolute)>=240:
            return prefix+'UNC'+slash+absolute[2:] if absolute.startswith(slash*2) else prefix+absolute
    return text


def _open_raster(path,*args,**kwargs):
    return rasterio.open(_raster_name(path),*args,**kwargs)


def _export_feature_raster(record,grid,crs,domain,schema,folder,cancelled,emit_fn,controller):
    """Block-wise physical SR -> named log/ratio stack on the training grid."""
    from shapely.geometry import mapping
    target=Path(folder)/'03_Feature_Stack.tif'
    temporary=target.with_name('features-'+uuid.uuid4().hex[:8]+'.part.tif')
    size=256;total=((grid['height']+size-1)//size)*((grid['width']+size-1)//size);done=0
    expected=['Log_'+key for key in schema.bands]+['Stumpf_BG','LogRatio_BR','LogRatio_CG','LogRatio_GN','LogRatio_RN','NDWI']
    profile=dict(driver='GTiff',height=grid['height'],width=grid['width'],count=len(expected),dtype='float32',
        crs=crs.to_wkt(),transform=grid['affine'],nodata=np.nan,compress='deflate')
    try:
        with ExitStack() as stack:
            views={}
            for key in schema.bands:
                spec=record['spectral']['bands'][key];source=stack.enter_context(_open_raster(spec['path']))
                if source.scales[int(spec.get('index',1))-1]!=1 or source.offsets[int(spec.get('index',1))-1]!=0:
                    raise ValueError('Feature input must already contain physical surface reflectance')
                views[key]=(stack.enter_context(WarpedVRT(source,crs=crs,transform=grid['affine'],width=grid['width'],height=grid['height'],
                    resampling=Resampling.nearest,dtype='float32',nodata=np.nan)),int(spec.get('index',1)))
            destination=stack.enter_context(_open_raster(temporary,'w',**profile))
            for index,name in enumerate(expected,1):destination.set_band_description(index,name)
            destination.update_tags(scientific_protocol=PROTOCOL_ID,sunglint='disabled_by_user',quantity='log_surface_reflectance_and_ratios',
                log_formula='ln(max(1000*SR,1e-4))',ratio_definition='ratio_of_log_bands',resampling='nearest')
            for top in range(0,grid['height'],size):
                for left in range(0,grid['width'],size):
                    _checkpoint_stop(cancelled,controller,'Stage 3 · Feature raster')
                    window=Window(left,top,min(size,grid['width']-left),min(size,grid['height']-top))
                    arrays={key:view.read(index,window=window,masked=True).astype(np.float64).filled(np.nan) for key,(view,index) in views.items()}
                    values,names=_construct_features(arrays,schema)
                    mask=geometry_mask([mapping(domain)],out_shape=values.shape[:2],transform=window_transform(window,grid['affine']),invert=True,all_touched=False)
                    values[~mask]=np.nan
                    destination.write(np.moveaxis(values,-1,0),window=window)
                    done+=1;emit_fn(dict(phase='feature_stack',done_blocks=done,total_blocks=total))
        os.replace(temporary,target)
    finally:temporary.unlink(missing_ok=True)
    _write_json(Path(folder)/'feature-recipe.json',dict(scientific_protocol=PROTOCOL_ID,sunglint=False,feature_names=expected,
        source_bands=record['spectral']['bands'],grid=dict(width=grid['width'],height=grid['height'],transform=grid['transform'],crs=crs.to_wkt()),
        formula='ln(max(1000*SR,1e-4))',feature_raster=str(target),sha256=_sha256(target),nodata='NaN',resampling='nearest'))
    return target


def _sample_month_features(record, grid, crs, domain, xy, schema, cancelled, emit_fn, controller):
    from rasterio.transform import Affine

    affine = grid["affine"]
    width, height = grid["width"], grid["height"]
    bands_meta = record["spectral"]["bands"]
    prepared_stack = record.get('_feature_stack')
    # With a prepared stack, only physical blue/green SR is needed by QC.
    # All log/ratio predictors are sampled from the same stack used for maps.
    read_bands = list(dict.fromkeys((schema.roles['blue'], schema.roles['green']))) if prepared_stack else list(schema.bands)

    rx = np.asarray([p[0] for p in xy], dtype=np.float64)
    ry = np.asarray([p[1] for p in xy], dtype=np.float64)
    col, row = (~affine) * (rx, ry)
    cc = np.floor(col).astype(int)
    rr = np.floor(row).astype(int)
    in_bounds = (cc >= 0) & (cc < width) & (rr >= 0) & (rr < height)
    positions = np.flatnonzero(in_bounds)
    blocks = {}
    for pos in positions:
        blocks.setdefault((int(rr[pos]) // 512, int(cc[pos]) // 512), []).append(pos)

    total_blocks = max(1, len(blocks) * len(read_bands))
    done_blocks = 0
    raw = {b: np.full(len(xy), np.nan, dtype=np.float64) for b in read_bands}

    from shapely.geometry import mapping
    dom_mapping = [mapping(domain)]

    with ExitStack() as stack:
        stack.enter_context(rasterio.Env(GDAL_CACHEMAX=64 * 1024 * 1024))
        vrts = {}
        for b in read_bands:
            spec = bands_meta[b]
            src = stack.enter_context(_open_raster(spec["path"]))
            vrts[b] = (
                stack.enter_context(
                    WarpedVRT(
                        src,
                        crs=crs,
                        transform=affine,
                        width=width,
                        height=height,
                        resampling=Resampling.nearest,
                        dtype="float32",
                        nodata=np.nan,
                    )
                ),
                int(spec.get("index", 1)),
            )

        for b in read_bands:
            vrt, bidx = vrts[b]
            for (br, bc), idx_list in blocks.items():
                _checkpoint_stop(cancelled, controller, f"Stage 3 · Sampling {b}")
                top, left = br * 512, bc * 512
                win = Window(left, top, min(512, width - left), min(512, height - top))
                tile = vrt.read(bidx, window=win, masked=True).astype(np.float64).filled(np.nan)
                dmask = geometry_mask(
                    dom_mapping,
                    out_shape=tile.shape,
                    transform=window_transform(win, affine),
                    invert=True,
                    all_touched=False,
                )
                tile[~dmask] = np.nan
                idx_arr = np.asarray(idx_list, dtype=int)
                raw[b][idx_arr] = tile[rr[idx_arr] - top, cc[idx_arr] - left]
                done_blocks += 1
                if done_blocks % 4 == 0 or done_blocks == total_blocks:
                    emit_fn({"phase": "matrix_sampling", "blocks": done_blocks, "total_blocks": total_blocks})

    if prepared_stack:
        feat_names = ['Log_'+key for key in schema.bands]+['Stumpf_BG','LogRatio_BR','LogRatio_CG','LogRatio_GN','LogRatio_RN','NDWI']
        with _open_raster(prepared_stack) as prepared:
            if tuple(prepared.descriptions)!=tuple(feat_names):raise ValueError('Prepared feature order changed')
            mat=np.asarray(list(prepared.sample(xy,masked=True)),dtype=np.float32)
            # Sampling outside the study/grid remains invalid, not a zero feature.
            mat[~in_bounds]=np.nan
    else:
        mat, feat_names = _construct_features(raw, schema)
    return raw, mat, feat_names


def _metrics_dict(y_true, y_pred) -> dict:
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) >= 2 else 0.0
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    mae = float(mean_absolute_error(y_true, y_pred))
    bias = float(np.mean(y_pred - y_true))
    denom = float(np.sum(np.abs(y_true)))
    wmape = float(np.sum(np.abs(y_true - y_pred)) / denom * 100.0) if denom > 0 else 0.0
    return {"R2": r2, "RMSE": rmse, "MAE": mae, "Bias": bias, "wMAPE": wmape}


def _train_month(*,image_id,X,y,w,xy,feature_names,defaults,out_root,cancelled,emit_fn,controller,cache,source_row_ids=None):
    n=len(y)
    if n<25:raise ValueError(f"Month {image_id}: insufficient retained points ({n} < 25)")
    X,y,w,xy=(np.asarray(value) for value in (X,y,w,xy))
    if not np.isfinite(X).all() or not np.isfinite(y).all() or not np.isfinite(w).all():
        raise ValueError('Training inputs contain nonfinite samples')
    if np.any(w<0):raise ValueError('Negative training sample weights')
    out_root=Path(out_root);search_dir=out_root/'Model_Search';bench_dir=search_dir/'benchmark'
    bench_dir.mkdir(parents=True,exist_ok=True)
    checkpoint=lambda unit:_checkpoint_stop(cancelled,controller,'Stage 3 · '+image_id+' · '+unit)
    emit_fn(dict(phase='feature_selection'))
    selection=automatic_ransac_selection(X,y,cancelled=cancelled)
    sel_indices=selection['indices'];corrs=selection['correlations'];thr=selection['threshold']
    groups,dev_idx,eval_idx=spatial_groups(xy)
    X_tr,y_tr,w_tr,g_tr=X[dev_idx][:,sel_indices],y[dev_idx],w[dev_idx],groups[dev_idx]
    X_ev,y_ev=X[eval_idx][:,sel_indices],y[eval_idx]
    emit_fn(dict(phase='spatial_split',development=len(dev_idx),evaluation=len(eval_idx),development_groups=4,evaluation_groups=1))
    base_indices=[i for i in defaults['selected_algos'] if i<15 and i!=10]
    ens_map={15:'Average',16:'Median',17:'Stacking'}
    ens_methods=[ens_map[i] for i in defaults['selected_algos'] if i in ens_map]
    candidates=[];preds_by_name={};failures={};searches={};total_units=len(base_indices)+len(ens_methods)
    for done,idx in enumerate(base_indices):
        checkpoint('Candidate '+str(idx))
        name,raw_model,_unused=get_model_and_params(idx,opt_idx=0,random_state=42,n_jobs=1)
        if raw_model is None:
            failures[name]=get_model_exclusion_reason(name)
            emit_fn(dict(phase='candidate_failed',model=name,message=failures[name]));continue
        if name=='CatBoost':raw_model.set_params(allow_writing_files=False)
        emit_fn(dict(phase='fit',model=name,done_units=done,total_units=total_units))
        try:
            model,details=tune_candidate(raw_model,name,X_tr,y_tr,w_tr,g_tr,trials=defaults['n_iterations'],
                cancelled=cancelled,checkpoint=checkpoint,event=emit_fn)
            predictions=np.asarray(model.predict(X_ev),dtype=float).ravel()
            metrics=_metrics_dict(y_ev,predictions)
            if not np.isfinite(list(metrics.values())).all():raise ValueError('Nonfinite selection metrics')
            searches[name]=details;preds_by_name[name]=predictions
            candidates.append(dict(Algorithm=name,Model=model,**metrics))
        except InterruptedError:raise
        except Exception as error:
            failures[name]=f'{type(error).__name__}: {error}'
            emit_fn(dict(phase='candidate_failed',model=name,message=failures[name]))
    if not candidates:raise ValueError('All candidate models failed for '+image_id)
    configuration=score_configuration()
    df_base=calculate_sdb_composite_score(pd.DataFrame(candidates),random_state=42,score_config=configuration)
    top3=df_base.sort_values('SDB_Score',ascending=False,kind='stable').head(3).to_dict('records')
    ensemble_members=[r['Algorithm'] for r in top3]
    if len(top3)==3:
        for method in ens_methods:
            checkpoint('Ensemble '+method);name='Ensemble ('+method+')'
            emit_fn(dict(phase='ensemble_fit',model=name,members=ensemble_members))
            try:
                model=CustomEnsembleRegressor([(r['Algorithm'],clone(r['Model'])) for r in top3],method=method)
                fit_with_confidence(model,X_tr,y_tr,w_tr)
                predictions=np.asarray(model.predict(X_ev),dtype=float).ravel()
                metrics=_metrics_dict(y_ev,predictions)
                if not np.isfinite(list(metrics.values())).all():raise ValueError('Nonfinite ensemble metrics')
                candidates.append(dict(Algorithm=name,Model=model,**metrics));preds_by_name[name]=predictions
            except InterruptedError:raise
            except Exception as error:failures[name]=f'{type(error).__name__}: {error}'
    else:
        for method in ens_methods:failures['Ensemble ('+method+')']='Three successful base models required for Top-3 ensembles'
    emit_fn(dict(phase='scoring'))
    df_all=calculate_sdb_composite_score(pd.DataFrame(candidates),random_state=42,score_config=configuration,out_dir=str(bench_dir),prefix='3_')
    ranked=[]
    for _,row in df_all.iterrows():
        ranked.append(dict(model=row['Algorithm'],baseline_score=float(row['SDB_Score']),
            mean_score=float(row['Mean_Score']),wins=int(str(row['Wins']).split('/')[0]),rounds=20,
            stability_percent=float(row['Stability']),metrics={k:float(row[k]) for k in ('R2','RMSE','MAE','Bias','wMAPE')}))
    winner_row=df_all.iloc[0];winner_name=winner_row['Algorithm'];winner_model=clone(winner_row['Model'])
    emit_fn(dict(phase='model_evaluation',selected=True,model=winner_name,R2=float(winner_row['R2']),RMSE=float(winner_row['RMSE']),
        score=float(winner_row['SDB_Score']),wins=ranked[0]['wins'],mean_score=ranked[0]['mean_score']))
    checkpoint('Final winner refit');emit_fn(dict(phase='refit',done_units=0,total_units=1))
    weighted=fit_with_confidence(winner_model,X[:,sel_indices],y,w)
    emit_fn(dict(phase='refit',done_units=1,total_units=1));emit_fn(dict(phase='model_save',done_units=0,total_units=1))
    order=[row['model'] for row in ranked]
    source_row_ids=np.arange(n) if source_row_ids is None else np.asarray(source_row_ids)
    np.savez_compressed(bench_dir/'paired-predictions.npz',actual=y_ev,predictions=np.vstack([preds_by_name[name] for name in order]),
        evaluation_row_ids=eval_idx,evaluation_source_row_ids=source_row_ids[eval_idx])
    selection.update(names=list(feature_names),selected_names=[feature_names[i] for i in sel_indices])
    protocol=dict(id=PROTOCOL_ID,sunglint=False,temporal_aggregation='Median of all accepted monthly SDB maps',
        score=configuration,selection_order=['Wins','Mean_Score','SDB_Score','R2'],spatial_clusters=5,inner_folds=4,seed=42,
        max_search_trials=defaults['n_iterations'],feature_count=len(feature_names),external_accuracy_validation=False,
        evaluation_role='internal model selection; QC and feature selection precede spatial split',
        stacking='Exploratory in-sample development predictions; not out-of-fold stacking',runtime_versions=runtime_versions())
    _write_json(bench_dir/'benchmark.json',dict(ranking=dict(ranked=ranked),prediction_order=order,feature_selection=selection,
        development_indices=dev_idx.tolist(),evaluation_indices=eval_idx.tolist(),groups=groups.tolist(),
        source_row_ids=source_row_ids.tolist(),failures=failures,searches=searches,ensemble_members=ensemble_members,scientific_protocol=protocol))
    _write_json(search_dir/'search.json',dict(benchmark_folder='benchmark',winner=winner_name,scientific_protocol=protocol))
    _write_json(bench_dir/'search-trials.json',searches)
    with (out_root/'3_All_Algorithms_Benchmark.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['Rank','Algorithm','R2','RMSE','MAE','Bias','wMAPE','SDB_Score','Mean_Score','Wins','Rounds','Stability_Percent'])
        for number,row in enumerate(ranked,1):
            m=row['metrics'];writer.writerow([number,row['model'],m['R2'],m['RMSE'],m['MAE'],m['Bias'],m['wMAPE'],row['baseline_score'],row['mean_score'],row['wins'],20,row['stability_percent']])
    with (out_root/'3_Feature_Selection.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['Feature','Correlation','Abs_Correlation','Threshold','Selected','Scope'])
        for j,name in enumerate(feature_names):writer.writerow([name,corrs[j],abs(corrs[j]),thr,j in sel_indices,selection['scope']])
    model_dir=out_root/'Trained_Model';model_dir.mkdir(parents=True,exist_ok=True)
    artifact=dict(model=winner_model,selected_indices=sel_indices,winner=winner_name,feature_names=list(feature_names),
        selected_feature_names=selection['selected_names'],scientific_protocol=protocol,sample_weight_applied=weighted)
    joblib.dump(artifact,model_dir/'model.joblib')
    _write_json(model_dir/'feature-recipe.json',{k:v for k,v in artifact.items() if k!='model'})
    with (out_root/'3_Feature_Analysis_Report.txt').open('w',encoding='utf-8') as stream:
        stream.write('Automatic-RANSAC feature selection\nScope: all retained samples before spatial split; scores are internal model selection.\n')
        stream.write('Threshold: '+str(thr)+'\nSelected features: '+', '.join(selection['selected_names'])+'\n')
        stream.write('Score weights R2/RMSE/wMAPE/abs(Bias)/MAE: 35/30/20/15/15, divided by 115.\n')
        stream.write('Winner: '+winner_name+'; decision: Wins, Mean Score, Initial Score, R2.\nSunglint: disabled by user. Temporal fusion: Median of all accepted maps.\n')
    from .analysis_plots import model_plots
    model_plots(out_root,dict(outputs=[dict(image_id=image_id,search_folder=str(search_dir))]),cancelled,include_scatter=True)
    emit_fn(dict(phase='model_save',done_units=1,total_units=1))
    return winner_name,winner_model,sel_indices,search_dir,model_dir


def _predict_and_filter_month(
    *,
    image_id: str,
    record: dict,
    model,
    sel_indices: list,
    schema,
    crs,
    domain,
    grid: dict,
    out_root: Path,
    median_size: int,
    slope_limit: float,
    cancelled,
    emit_fn,
    controller,
):
    from shapely.geometry import mapping

    raw_tif = out_root / "3_Initial_Global_Depth_Raw.tif"
    filt_tif = out_root / "3_Initial_Global_Depth_Cleaned.tif"
    affine = grid["affine"]
    width, height = grid["width"], grid["height"]
    bands_meta = record["spectral"]["bands"]
    dom_mapping = [mapping(domain)]

    block_size = 256
    cols_n = (width + block_size - 1) // block_size
    rows_n = (height + block_size - 1) // block_size
    total_blocks = max(1, cols_n * rows_n)
    done_blocks = 0

    with ExitStack() as stack:
        stack.enter_context(rasterio.Env(GDAL_CACHEMAX=64 * 1024 * 1024))
        vrts = {}
        for b in schema.bands:
            spec = bands_meta[b]
            src = stack.enter_context(_open_raster(spec["path"]))
            vrts[b] = (
                stack.enter_context(
                    WarpedVRT(
                        src,
                        crs=crs,
                        transform=affine,
                        width=width,
                        height=height,
                        resampling=Resampling.nearest,
                        dtype="float32",
                        nodata=np.nan,
                    )
                ),
                int(spec.get("index", 1)),
            )

        prof = {
            "driver": "GTiff",
            "width": width,
            "height": height,
            "count": 1,
            "dtype": "float32",
            "crs": crs.to_wkt(),
            "transform": affine,
            "nodata": -9999.0,
            "compress": "deflate",
        }
        prepared_features=stack.enter_context(_open_raster(record['_feature_stack'])) if record.get('_feature_stack') else None
        expected_feature_names=['Log_'+key for key in schema.bands]+['Stumpf_BG','LogRatio_BR','LogRatio_CG','LogRatio_GN','LogRatio_RN','NDWI']
        if prepared_features is not None and tuple(prepared_features.descriptions)!=tuple(expected_feature_names):
            raise ValueError('Raster feature names/order differ from the model recipe')
        dst = stack.enter_context(_open_raster(raw_tif, "w", **prof))
        dst.update_tags(target_quantity="orthometric_height_m", stage="3_raw", vertical_reference="EGM2008 geoid; signed elevation")
        dst.set_band_description(1, "SDB elevation (m)")

        for by in range(rows_n):
            for bx in range(cols_n):
                _checkpoint_stop(cancelled, controller, f"Stage 3 · {image_id} · Map prediction")
                y0 = by * block_size
                x0 = bx * block_size
                h_b = min(block_size, height - y0)
                w_b = min(block_size, width - x0)
                win = Window(x0, y0, w_b, h_b)
                dom_mask = geometry_mask(
                    dom_mapping,
                    out_shape=(h_b, w_b),
                    transform=window_transform(win, affine),
                    invert=True,
                    all_touched=False,
                )
                out_tile = np.full((h_b, w_b), -9999.0, dtype=np.float32)
                if np.any(dom_mask) and prepared_features is not None:
                    block=prepared_features.read(window=win,masked=True).astype(np.float32).filled(np.nan)
                    X_blk=np.moveaxis(block,0,-1).reshape(-1,len(expected_feature_names))
                    selected=X_blk[:,sel_indices]
                    good=dom_mask.ravel() & np.all(np.isfinite(X_blk),axis=1)
                    if good.any():out_tile.ravel()[good]=np.asarray(model.predict(selected[good]),dtype=np.float32)
                elif np.any(dom_mask):
                    b_dict = {}
                    valid = dom_mask.copy()
                    for b in schema.bands:
                        vrt, bidx = vrts[b]
                        arr = vrt.read(bidx, window=win, masked=True).astype(np.float64).filled(np.nan)
                        b_dict[b] = arr.ravel()
                        valid &= np.isfinite(arr)
                    flat_valid = np.flatnonzero(valid.ravel())
                    if len(flat_valid):
                        sub_dict = {k: v[flat_valid] for k, v in b_dict.items()}
                        X_blk, prediction_feature_names = _construct_features(sub_dict, schema)
                        X_blk_sel = X_blk[:, sel_indices]
                        finite_rows = np.all(np.isfinite(X_blk_sel), axis=1)
                        if np.any(finite_rows):
                            preds = model.predict(X_blk_sel[finite_rows])
                            out_flat = out_tile.ravel()
                            out_flat[flat_valid[finite_rows]] = np.asarray(preds, dtype=np.float32)
                dst.write(out_tile, 1, window=win)
                done_blocks += 1
                emit_fn({"phase": "map_prediction", "done_blocks": done_blocks, "total_blocks": total_blocks})

    # Apply Median filter + positive elevation guard + Bathymetrix-AI slope_filter_depth
    _checkpoint_stop(cancelled, controller, f"Stage 3 · {image_id} · Post-filter")
    emit_fn({"phase": "median_filter", "done_blocks": 0, "total_blocks": 1})
    med_tif = out_root / "3_Initial_Global_Depth_Median.tif"
    with _open_raster(raw_tif) as src:
        arr = src.read(1).astype(np.float32)
        p = src.profile.copy()
    valid = (arr != -9999.0) & np.isfinite(arr) & (arr <= 0.0)
    if median_size > 1:
        tmp = np.where(valid, arr, 0.0).astype(np.float32)
        filt = median_filter(tmp, size=int(median_size))
        arr = np.where(valid, filt, -9999.0).astype(np.float32)
        del tmp, filt
    else:
        arr = np.where(valid, arr, -9999.0).astype(np.float32)
    p.update(nodata=-9999.0, dtype="float32")
    with _open_raster(med_tif, "w", **p) as dst:
        dst.write(arr, 1)
        dst.update_tags(target_quantity="orthometric_height_m", stage="3_median")
    del arr, valid
    gc.collect()
    emit_fn({"phase": "median_filter", "done_blocks": 1, "total_blocks": 1})

    emit_fn({"phase": "slope_filter", "done_blocks": 0, "total_blocks": 1})
    if slope_limit and float(slope_limit) > 0:
        slope_filter_depth(_raster_name(med_tif), float(slope_limit), _raster_name(filt_tif), feedback=_NullFeedback(controller, cancelled))
        with _open_raster(filt_tif, "r+") as dst:
            dst.update_tags(target_quantity="orthometric_height_m", stage="3_filtered")
    else:
        os.replace(med_tif, filt_tif)
    emit_fn({"phase": "slope_filter", "done_blocks": 1, "total_blocks": 1})
    return raw_tif, filt_tif


def run_saved_project(project_json, *, use_osw: bool, use_water: bool = False, output_root=None,
                      median_size: int = 3, slope_limit: float = 35.0, refilter_from=None,
                      controller: ExecutionController = None, cancelled=lambda: False, progress=lambda e: None):
    """Run Studio Stage 3 in-process using Bathymetrix-AI's scientific engine."""
    defaults = _masterflow_defaults()
    median_size = int(median_size if median_size is not None else defaults["median_size"])
    slope_limit = float(slope_limit if slope_limit is not None else defaults["slope_threshold"])

    proj_path = Path(project_json).resolve()
    project = proj_path.parent
    inspected = inspect_project(proj_path, use_osw=bool(use_osw), use_water=bool(use_water))
    data = inspected["data"]
    records = sorted(inspected["records"], key=lambda r: r["month"])
    schema = inspected["schema"]
    crs = inspected["crs"]
    domain = inspected["domain"]
    source = inspected["source"]
    accepted = inspected["accepted"]
    point_policy = point_filter_policy(data)

    from .runtime_paths import aggregated_results_dir
    from .folder_layout import ensure_layout,preserve_previous_protocol,write_guide
    ensure_layout(project)
    previous_archive=preserve_previous_protocol(project,PROTOCOL_ID) if output_root is None else None
    run_dir = Path(output_root) if output_root else aggregated_results_dir(project)
    run_dir.mkdir(parents=True, exist_ok=True)
    prep_dir = run_dir / "prepared-inputs"
    prep_dir.mkdir(parents=True, exist_ok=True)
    ops_log = run_dir / "operations.jsonl"
    if ops_log.exists():
        ops_log.unlink()

    status = {
        "schema": "bathymetrix.stage3-run.v1",
        "status": "running",
        "image_ids": [f"{data['year']}-{str(r['month']).zfill(2)}:stage3" for r in records],
        "external_validation_performed": False,
        "test_status": "scientific_accuracy_not_validated",
        "filtering": {"median_size": median_size, "slope_limit": slope_limit, "slope_enabled": bool(slope_limit and slope_limit > 0)},
        "outputs": [],
        "previous_results_backup": str(previous_archive) if previous_archive else None,
        "scientific_protocol": {"id": PROTOCOL_ID, "sunglint": False, "temporal_aggregation": "Median", "temporal_members": "all accepted monthly maps", "score": score_configuration()},
    }
    _write_json(run_dir / "status.json", status)

    observer = PhaseObserver(controller=controller, emit_fn=progress)

    def emit(image_id: str, event: dict):
        rec = {**event, "image_id": image_id}
        with (run_dir / "operations.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(rec, allow_nan=False) + "\n")
        observer.emit(rec)

    cache = Checkpoints(project_path(project, 'cache/stage3-checkpoints') / hashlib.sha256(str(data.get("sensor", "")).encode()).hexdigest()[:16])

    try:
        with activate_checkpoints(cache):
            emit("system", {"phase": "input_validation"})
            # Load accepted points
            from pyproj import Transformer
            from shapely.geometry import Point
            from shapely.ops import transform as shp_transform
            from shapely.prepared import prep

            to_proj = Transformer.from_crs(4326, crs, always_xy=True)
            domain_proj = shp_transform(to_proj.transform, domain)
            prep_dom = prep(domain_proj)
            grid = _build_grid(domain_proj, schema.resolution)

            rows = []
            with Path(source).open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    rows.append(row)

            selected_indices = accepted.get("indices")
            if selected_indices is not None:
                selected_rows = [(idx, rows[idx]) for idx in selected_indices if 0 <= idx < len(rows)]
            else:
                selected_rows = list(enumerate(rows))

            pts_lon, pts_lat, pts_z, pts_w, pts_ids = [], [], [], [], []
            hf = inspected["height_field"]
            for src_i, row in selected_rows:
                try:
                    lon = float(row["longitude"])
                    lat = float(row["latitude"])
                    z = float(row[hf])
                    conf = float(row.get("confidence", 1.0))
                    if np.isfinite([lon, lat, z, conf]).all() and z != 0:
                        pts_lon.append(lon)
                        pts_lat.append(lat)
                        pts_z.append(z)
                        pts_w.append(1.0 if is_insitu(data) else conf)
                        pts_ids.append(src_i)
                except (KeyError, ValueError, TypeError):
                    continue

            px, py = to_proj.transform(pts_lon, pts_lat)
            xy_all = np.column_stack((np.asarray(px, dtype=np.float64), np.asarray(py, dtype=np.float64)))
            y_all = np.asarray(pts_z, dtype=np.float64)
            w_all = np.asarray(pts_w, dtype=np.float64)
            inside_dom = np.array([prep_dom.covers(Point(a, b)) for a, b in xy_all], dtype=bool)

            prepared_matrices = []
            filtered_maps = []
            blue_k = schema.roles["blue"]
            green_k = schema.roles["green"]

            for img_i, record in enumerate(records):
                m_str = f"{data['year']}-{str(record['month']).zfill(2)}"
                image_id = f"{m_str}:stage3"
                from .runtime_paths import scene_phase_dir
                scene_name = f"Scene_{img_i + 1:02d}_{m_str}"
                p1_dir = scene_phase_dir(project, scene_name, "Phase_01_Preprocessing", output_root=output_root)
                p2_dir = scene_phase_dir(project, scene_name, "Phase_02_Filtering", output_root=output_root)
                p3_dir = scene_phase_dir(project, scene_name, "Phase_03_Initial_Modeling", output_root=output_root)
                p1_dir.mkdir(parents=True, exist_ok=True)
                p2_dir.mkdir(parents=True, exist_ok=True)
                p3_dir.mkdir(parents=True, exist_ok=True)
                try:
                    import geopandas as gpd
                    from shapely.geometry import shape as _shp_shape
                    gpd.GeoDataFrame({"Name": ["Study area"]}, geometry=[_shp_shape(data["area"])], crs=4326).to_file(
                        p1_dir / "Study_Area.gpkg", driver="GPKG", index=False
                    )
                    if use_osw and (data.get("osw") or {}).get("accepted"):
                        osw_poly = Path(data["osw"]["run"]) / "accepted" / "polygon.geojson"
                        if osw_poly.is_file():
                            gpd.read_file(osw_poly).to_file(p1_dir / "07_OSW_Boundary_Polygon.gpkg", driver="GPKG", index=False)
                except Exception:
                    pass
                cache.scope = image_id
                _checkpoint_stop(cancelled, controller, f"Stage 3 · Month {m_str}")
                emit(image_id, {"phase": "image_started", "image_number": img_i + 1, "image_count": len(records)})

                record=dict(record)
                record['_feature_stack']=str(_export_feature_raster(record,grid,crs,domain_proj,schema,p1_dir,cancelled,
                    lambda event:emit(image_id,event),controller))
                raw_dict, mat, feat_names = _sample_month_features(
                    record, grid, crs, domain_proj, xy_all, schema, cancelled,
                    lambda ev: emit(image_id, ev), controller,
                )
                finite_feat = np.all(np.isfinite(mat), axis=1)

                emit(image_id, {"phase": "point_quality_started"})
                usable=inside_dom & finite_feat
                diagnostic={key:np.full(len(y_all),np.nan) for key in ('ratio','residual','sigma')}
                trend=np.zeros(len(y_all),dtype=bool)
                if point_policy == POINT_QC_POLICY:
                    positions=np.flatnonzero(usable)
                    try:
                        qc=huber_variance_fit(raw_dict[blue_k][positions],raw_dict[green_k][positions],y_all[positions],cancelled=cancelled)
                    except ValueError as error:
                        raise ValueError(f'Month {m_str}: quality filtering unavailable ({error}); no unfiltered fallback') from error
                    keep=np.zeros(len(y_all),dtype=bool);keep[positions]=qc.keep
                    reasons=np.where(inside_dom,'invalid_features','outside_domain').astype('U40');reasons[positions]=qc.reasons
                    for key in diagnostic:diagnostic[key][positions]=getattr(qc,key)
                    trend[positions]=qc.trend_inlier
                else:
                    emit(image_id, {"phase": "point_quality_skipped"})
                    keep=usable;reasons=np.where(keep,'filter_disabled','outside_domain')

                eligible = np.flatnonzero(keep)
                retained_cnt = int(len(eligible))
                rejected_cnt = int(len(y_all) - retained_cnt)
                emit(image_id, {"phase": "point_quality_completed", "retained": retained_cnt, "rejected": rejected_cnt})

                qc_csv = prep_dir / f"point_quality_{record['month']:02d}.csv"
                with qc_csv.open("w", encoding="utf-8", newline="") as cf:
                    cw = csv.writer(cf)
                    cw.writerow(["source_index","retained","reason","height_m","ratio","residual_m","sigma_m","trend_inlier","blue_sr","green_sr"])
                    for k_i in range(len(y_all)):
                        r_lbl = "outside_domain" if not inside_dom[k_i] else ("invalid_features" if not finite_feat[k_i] else str(reasons[k_i]))
                        cw.writerow([pts_ids[k_i],bool(keep[k_i]),r_lbl,y_all[k_i],diagnostic["ratio"][k_i],diagnostic["residual"][k_i],diagnostic["sigma"][k_i],bool(trend[k_i]),raw_dict[blue_k][k_i],raw_dict[green_k][k_i]])
                import shutil as _shutil
                _shutil.copy2(qc_csv, p2_dir / f"point_quality_{record['month']:02d}.csv")

                meta_name = f"month-{int(record['month']):02d}.npz.json"
                _write_json(
                    prep_dir / meta_name,
                    {
                        "image_id": image_id,
                        "point_quality_file": qc_csv.name,
                        "point_quality_sha256": _sha256(qc_csv),
                        "accepted_count": int(len(y_all)),
                        "eligible_count": retained_cnt,
                        "source_count": len(rows),
                        "point_quality_policy": point_policy,
                    },
                )
                prepared_matrices.append(meta_name)

                winner_name, winner_model, sel_indices, search_dir, model_dir = _train_month(
                    image_id=image_id,
                    X=mat[eligible],
                    y=y_all[eligible],
                    w=w_all[eligible],
                    xy=xy_all[eligible],
                    feature_names=feat_names,
                    defaults=defaults,
                    out_root=p3_dir,
                    cancelled=cancelled,
                    emit_fn=lambda ev, iid=image_id: emit(iid, ev),
                    controller=controller,
                    cache=cache,
                    source_row_ids=np.asarray(pts_ids)[eligible],
                )

                raw_tif, filt_tif = _predict_and_filter_month(
                    image_id=image_id,
                    record=record,
                    model=winner_model,
                    sel_indices=sel_indices,
                    schema=schema,
                    crs=crs,
                    domain=domain_proj,
                    grid=grid,
                    out_root=p3_dir,
                    median_size=median_size,
                    slope_limit=slope_limit,
                    cancelled=cancelled,
                    emit_fn=lambda ev, iid=image_id: emit(iid, ev),
                    controller=controller,
                )
                filtered_maps.append(str(filt_tif))
                status["outputs"].append({
                    "image_id": image_id,
                    "winner": winner_name,
                    "search_folder": str(search_dir),
                    "model_folder": str(model_dir),
                    "raw_raster": str(raw_tif),
                    "filtered_raster": str(filt_tif),
                })
                _write_json(run_dir / "status.json", status)
                emit(image_id, {"phase": "image_completed", "winner": winner_name})
                del raw_dict, mat, winner_model
                gc.collect()

            _write_json(
                prep_dir / "status.json",
                {"point_quality_policy": point_policy, "matrices": prepared_matrices, "point_source": str(source)},
            )
            _write_json(
                run_dir / "prepared-inputs.json",
                {"folder": str(prep_dir), "status_sha256": _sha256(prep_dir / "status.json")},
            )

            _checkpoint_stop(cancelled, controller, "Stage 3 · Temporal Median Fusion")
            emit("combined", {"phase": "temporal_median", "done_blocks": 0, "total_blocks": 1})
            combined_tif = run_dir / "Aggregated_Depth_Median.tif"
            if len(filtered_maps) == 1:
                import shutil
                shutil.copy2(filtered_maps[0], combined_tif)
            else:
                fused=spatiospectral_aggregate([_raster_name(path) for path in filtered_maps], _raster_name(combined_tif), method="Median", feedback=_NullFeedback(controller, cancelled))
                if fused is False:raise InterruptedError("Temporal median cancelled")
            with _open_raster(combined_tif, "r+") as dst:
                dst.update_tags(target_quantity="orthometric_height_m", stage="3_combined", vertical_reference="EGM2008 geoid; signed elevation")
                dst.set_band_description(1, "Global SDB elevation (m)")
            if use_osw and (data.get("osw") or {}).get("accepted"):
                try:
                    import geopandas as gpd
                    osw_poly = Path(data["osw"]["run"]) / "accepted" / "polygon.geojson"
                    if osw_poly.is_file():
                        gpd.read_file(osw_poly).to_file(run_dir / "Aggregated_OSW_Boundary_Polygon.gpkg", driver="GPKG", index=False)
                except Exception:
                    pass
            emit("combined", {"phase": "temporal_median", "done_blocks": 1, "total_blocks": 1})

            status.update(status="complete", combined_raster=str(combined_tif))
            _write_json(run_dir / "status.json", status)
            provenance = {
                "schema": 1,
                "operation": "stage3_sdb_processing",
                "status": "complete",
                "run_folder": str(run_dir),
                "crs": str(crs),
                "used_osw": bool(use_osw),
                "used_water": bool(use_water),
                "filtering": dict(status.get("filtering") or {}),
                "composites_count": len(records),
                "outputs_count": len(status.get("outputs") or []),
                "combined_raster": str(combined_tif),
                "timing": controller.timing_summary() if (controller is not None and hasattr(controller, "timing_summary")) else None,
            }
            provenance["scientific_protocol"]=status["scientific_protocol"]
            _write_json(run_dir / "run_provenance.json", provenance)
            write_guide(project,detailed=True)
            return run_dir
    except BaseException as exc:
        status.update(
            status="paused" if isinstance(exc, Paused) else "cancelled" if isinstance(exc, (InterruptedError, KeyboardInterrupt)) else "failed",
            error={"type": type(exc).__name__, "message": str(exc)},
        )
        _write_json(run_dir / "status.json", status)
        raise
