"""Accepted monthly GeoTIFF layers;no carried Scene preview sources."""
from pathlib import Path
import json
from .qt_compat import QTimer
from .qt_compat import QImage
from .median_display import title
from ...core.studio_adapters.preview_process import render_median
from ...core.studio_adapters.progress import SliceLog
class MedianLayersMixin:
    def restore_created_mask_layers(self):
        if not self.area:return
        from .osw_bridge import polygon
        if (self.water_state or {}).get('accepted'):
            try:
                from ...core.studio_adapters.engine import workflow
                from ...core.studio_adapters.domain import water_polygon
                source=water_polygon(dict(area=self.area.wgs84,composites=self.composites,water=self.water_state),self.project)
                self.map.set_water(polygon(source))
            except (OSError,ValueError,KeyError):self.map.set_water(None);self.log('Accepted Water Mask display unavailable;original data retained.')
        if (self.osw_state or {}).get('accepted'):
            try:
                from .osw_bridge import review_records
                payload,_=review_records(self.osw_state,self.composites);self.map.set_osw(polygon(payload['polygon_path']))
            except (OSError,ValueError,KeyError):self.map.set_osw(None);self.log('Accepted OSW display unavailable;original data retained.')
    def median_signature(self):
        return (str(self.project),tuple((r['path'],r['sha256'],r.get('use',True)) for r in self.composites),bool(self.reviewed))
    def retain_accepted_imagery(self):
        if '2' in getattr(self,'_reset_stale',{}):return
        selected=[r for r in self.composites if self.reviewed and r.get('use',True)]
        allowed={'median:'+r['path'] for r in selected}
        for key in list(self.map.layers):
            if key.startswith(('scene:','preview:','review:')) or (key.startswith('median:') and key not in allowed):self.map.remove_layer(key)
        if self.preview_item or self.median_preview_visible or self.pending_preview:
            self.preview_item=None;self.median_preview_result=None;self.median_preview_visible=False;self.pending_preview=None;self.preview_generation+=1;self.preview_timer.stop()
            if self.preview_job:self.preview_job.cancel.set()
        for i,record in enumerate(selected):
            key='median:'+record['path'];previous=self.map.layers.get(key,{})
            if not previous.get('accepted_median') or previous.get('source_sha256')!=record['sha256']:
                self.map.remove_layer(key);previous={}
            shown=previous.get('visible',i==0)
            named=dict(record,year=record.get('year',int(self.year.currentText())))
            self.map.register_layer(key,'Monthly Median · '+title(named),'raster',shown,{'description':'Accepted monthly GeoTIFF · RGB Red / Green / Blue'})
            self.map.layers[key].update(source_path=record['path'],source_sha256=record['sha256'],month=record['month'],year=named['year'],accepted_median=True)
        self.refresh_continue()
        if selected and not getattr(self,'_median_load_scheduled',False):
            self._median_load_scheduled=True;QTimer.singleShot(0,self.load_accepted_median_layers)
    def show_accepted_median(self,record):
        self.retain_accepted_imagery();key='median:'+record['path']
        for existing,row in list(self.map.layers.items()):
            if row.get('accepted_median'):self.map.set_layer_visibility(existing,existing==key)
        self.median_toolbar.hide();self.scene_panel.setVisible(self.index==2)
        self.map_status.setText(self.map.layers[key]['label'])
        if self.map.roi:self.map.fit(self.map.roi)
    def load_accepted_median_layers(self):
        self._median_load_scheduled=False
        if self._closing or self.job or not self.reviewed or not self.area or '2' in getattr(self,'_reset_stale',{}):return
        records=[r for r in self.composites if r.get('use',True) and 'median:'+r['path'] not in self.map.raster_layers]
        if not records:return
        area=self.area;signature=self.median_signature()
        from shapely.geometry import shape
        from ...core.studio_adapters.domain import _reproject_geom
        viewport=_reproject_geom(shape(area.wgs84),4326,3857).bounds
        def work(log,cancel):
            results=[]
            for i,record in enumerate(records):
                if cancel():raise InterruptedError('Median layer loading cancelled')
                results.append((record,render_median(record,area,viewport,(1200,1200),SliceLog(log,100*i/len(records),100*(i+1)/len(records)),cancel)))
            return results
        def ready(results):
            if signature!=self.median_signature():return
            for record,result in results:
                key='median:'+record['path']
                if key not in self.map.layers or result.get('empty'):continue
                image=QImage(result['rgba'],result['width'],result['height'],result['width']*4,QImage.Format_RGBA8888).copy()
                self.map.layers[key]['display_whole_roi']=True;self.map.set_raster_image(key,image,result['bounds'],self.map.layers[key]['label'])
            self.map.apply_layer_order();self.log('Accepted monthly Median layers loaded from local GeoTIFF files.');self.save_project(silent=True)
        self.run_job(work,ready,operation='median_layers')
