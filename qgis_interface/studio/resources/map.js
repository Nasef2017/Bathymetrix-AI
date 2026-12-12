"use strict";
let map,bridge,loaded=false,draw=false,drawMode="study",identifyMode=false,vertices=[],pending=[];
let language="en";let polygonStyle={opacity:.25,water:"#2878d0",osw:"#e8c55a"};
const mapNames={en:"English",ar:"العربية",fr:"Français",sw:"Kiswahili",ja:"日本語",zh:"中文",it:"Italiano",el:"Ελληνικά"};
function nameField(code){return ["coalesce",["get","name:"+code],["get","name_"+code],["get","name:en"],["get","name_en"],["get","name:latin"],["get","name_int"],["get","name"],""];}
function localizedStyle(style){
  for(const layer of style.layers||[]){
    const field=layer.layout?.["text-field"];
    if(layer.type==="symbol" && field && JSON.stringify(field).includes("name"))layer.layout["text-field"]=nameField(language);
  }
  style.metadata={...(style.metadata||{}),"bathymetrix:language":language};return style;
}
function basemapNote(){return "OpenStreetMap · "+mapNames[language];}
function dataSource(id,data){
  if(map.getSource(id))map.getSource(id).setData(data);
  else map.addSource(id,{type:"geojson",data});
}
function addLine(id,source,color,width){
  if(!map.getLayer(id))map.addLayer({id,type:"line",source,paint:{"line-color":color,"line-width":width}});
}
function renderDraft(){
  const features=vertices.map((point,index)=>({type:"Feature",properties:{vertex:index+1},geometry:{type:"Point",coordinates:point}}));
  if(vertices.length>=2)features.push({type:"Feature",properties:{},geometry:{type:"LineString",coordinates:vertices}});
  dataSource("draft",{type:"FeatureCollection",features});addLine("draft-line","draft","#e59a20",2);
  if(!map.getLayer("draft-vertices"))map.addLayer({id:"draft-vertices",type:"circle",source:"draft",filter:["==",["geometry-type"],"Point"],paint:{"circle-radius":5,"circle-color":"#e59a20","circle-stroke-color":"#ffffff","circle-stroke-width":2}});
  map.moveLayer("draft-line");map.moveLayer("draft-vertices");
}
function perform(fn){if(loaded)fn();else pending.push(fn);}
function syncCamera(){if(bridge){const c=map.getCenter();bridge.camera(JSON.stringify([c.lng,c.lat,map.getZoom()+1]));}}
const infoCursor='url("data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="18" height="22" viewBox="0 0 28 32"><path d="M2 2v23l6-7 6 12 5-2-6-12h10z" fill="white" stroke="#183c64" stroke-width="1.5"/><circle cx="21" cy="8" r="6" fill="#176fc0"/><text x="19" y="12" fill="white" font-size="12">i</text></svg>')+'") 1 1, help';
window.bathymetrix={
 resize(){perform(()=>map.resize());},
 setIdentify(enabled){perform(()=>{identifyMode=!!enabled;if(!identifyMode)bathymetrix.setIdentifyLocation(null);cancelDraw();map.getCanvas().style.cursor=identifyMode?infoCursor:"";bridge?.toolMode(identifyMode?"identify":"pan");});},
 setLanguage(code){language=Object.hasOwn(mapNames,code)?code:"en";perform(()=>{
   for(const layer of map.getStyle().layers||[]){const field=layer.layout?.["text-field"];
     if(layer.type==="symbol" && field && JSON.stringify(field).includes("name"))map.setLayoutProperty(layer.id,"text-field",nameField(language));}
   if(!map.getSource("scene-image"))document.querySelector("#note").textContent=basemapNote();
 });},
 setView(lon,lat,zoom){perform(()=>map.jumpTo({center:[lon,lat],zoom:zoom-1}));},
 resetArea(){perform(()=>{cancelDraw();if(map.getLayer("study-outline"))map.removeLayer("study-outline");if(map.getSource("study-area"))map.removeSource("study-area");bathymetrix.clearOverlay();});},
 setRoi(geometry){perform(()=>{dataSource("study-area",{type:"Feature",geometry,properties:{}});addLine("study-outline","study-area","#1375be",2);});},
 beginDeepReferenceDraw(){bathymetrix.beginDraw("deep_reference");},
 cancelDrawing(){perform(cancelDraw);},
 setDeepReference(geometry){perform(()=>{dataSource("deep-reference",{type:"FeatureCollection",features:geometry?[{type:"Feature",geometry,properties:{}}]:[]});addLine("deep-reference-outline","deep-reference","#d83ec2",1.25);map.setPaintProperty("deep-reference-outline","line-opacity",0.8);document.querySelector("#deep-reference-key").hidden=!geometry;map.setPaintProperty("deep-reference-outline","line-dasharray",[3,2]);map.moveLayer("deep-reference-outline");if(map.getLayer("atl24-points"))map.moveLayer("atl24-points");});},
 beginDraw(mode="study"){perform(()=>{identifyMode=false;bathymetrix.setIdentifyLocation(null);cancelDraw();bridge?.toolMode(mode==="profile"?"profile":"draw");drawMode=mode;draw=true;vertices=[];renderDraft();map.doubleClickZoom.disable();map.getCanvas().style.cursor="crosshair";document.querySelector("#help").hidden=false;document.querySelector("#help").textContent=interfaceLabels.drawHelp||"Click vertices · Double-click to finish · Right-click to cancel";});},
 clearOverlay(){perform(()=>{if(map.getLayer("scene-image"))map.removeLayer("scene-image");if(map.getSource("scene-image"))map.removeSource("scene-image");document.querySelector("#note").textContent=basemapNote();});},
 setOverlay(url,coordinates,note){perform(()=>{bathymetrix.clearOverlay();map.addSource("scene-image",{type:"image",url,coordinates});
   map.addLayer({id:"scene-image",type:"raster",source:"scene-image",paint:{"raster-fade-duration":0}},map.getLayer("study-outline")?"study-outline":undefined);
   if(map.getLayer("osw-fill"))map.moveLayer("osw-fill");
   if(map.getLayer("osw-outline"))map.moveLayer("osw-outline");
   if(map.getLayer("deep-reference-outline"))map.moveLayer("deep-reference-outline");
   if(map.getLayer("atl24-points"))map.moveLayer("atl24-points");
   document.querySelector("#note").textContent=note;});},
 setOsw(geometry){perform(()=>{dataSource("osw-polygon",{type:"FeatureCollection",features:geometry?[{type:"Feature",geometry,properties:{}}]:[]});
   if(!map.getLayer("osw-fill"))map.addLayer({id:"osw-fill",type:"fill",source:"osw-polygon",paint:{"fill-color":polygonStyle.osw,"fill-opacity":polygonStyle.opacity,"fill-antialias":false}});
   addLine("osw-outline","osw-polygon","#d7b54d",0.65);map.setPaintProperty("osw-outline","line-opacity",0.65);map.moveLayer("osw-fill");map.moveLayer("osw-outline");
   if(map.getLayer("deep-reference-outline"))map.moveLayer("deep-reference-outline");if(map.getLayer("atl24-points"))map.moveLayer("atl24-points");document.querySelector("#osw-key").hidden=!geometry;
 });},
 setPoints(features,meta={}){perform(()=>{dataSource("atl24-points",{type:"FeatureCollection",features});
   const known=Number.isFinite(meta.min)&&Number.isFinite(meta.max);
   const color=!known?"#777777":meta.max<=meta.min?"#169b93":["interpolate",["linear"],["get","height"],meta.min,"#d63024",meta.min+(meta.max-meta.min)*.25,"#9baf16",(meta.min+meta.max)/2,"#169b93",meta.min+(meta.max-meta.min)*.75,"#2469d0",meta.max,"#8230c8"];
   const expression=known?["case",["==",["get","height"],null],"#777777",color]:color;
   if(!map.getLayer("atl24-points"))map.addLayer({id:"atl24-points",type:"circle",source:"atl24-points",paint:{"circle-radius":3.5,"circle-stroke-color":"#ffffff","circle-stroke-width":0.7,"circle-color":expression}});
   else map.setPaintProperty("atl24-points","circle-color",expression);
   map.moveLayer("atl24-points");const legend=document.querySelector("#point-legend");legend.hidden=features.length===0;
   document.querySelector("#height-title").textContent=(meta.field||"ortho_h")+" · m";
   document.querySelector("#height-min").textContent=known?meta.min.toFixed(2):"Unknown";
   document.querySelector("#height-max").textContent=known?meta.max.toFixed(2):"Unknown";
   document.querySelector("#height-reference").textContent=meta.reference||"Height reference unavailable";
 });}

};
// Persistent application layers;display toggles never alter processing selections.
const rasterIds=new Map(),rasterNotes=new Map(),rasterVisibility=new Map();let rasterSequence=0,displayOrder=[];
function refreshRasterNote(){const row=[...displayOrder].reverse().find(v=>v.kind==='raster'&&rasterVisibility.get(v.id)&&map.getLayer(rasterIds.get(v.id)));document.querySelector('#note').textContent=row?(rasterNotes.get(row.id)||'Monthly Median'):basemapNote();}
function rasterId(key){if(!rasterIds.has(key))rasterIds.set(key,'raster-'+(++rasterSequence));return rasterIds.get(key);}
function vectorGeometry(source,geometry,color,fill){
 dataSource(source,{type:'FeatureCollection',features:geometry?[{type:'Feature',geometry,properties:{}}]:[]});
 if(fill&&!map.getLayer(source+'-fill'))map.addLayer({id:source+'-fill',type:'fill',source,paint:{'fill-color':color,'fill-opacity':polygonStyle.opacity}});
 addLine(source+'-outline',source,color,1.4);
 if(map.getLayer('atl24-points'))map.moveLayer('atl24-points');
}
bathymetrix.setRasterLayer=(key,url,coordinates,note,visible=true)=>perform(()=>{
 const id=rasterId(key);rasterNotes.set(key,note);rasterVisibility.set(key,visible);
 if(map.getLayer(id))map.removeLayer(id);if(map.getSource(id))map.removeSource(id);
 map.addSource(id,{type:'image',url,coordinates});map.addLayer({id,type:'raster',source:id,layout:{visibility:visible?'visible':'none'},paint:{'raster-fade-duration':0}},map.getLayer('study-outline')?'study-outline':undefined);
 for(const layer of ['water-polygon-fill','water-polygon-outline','osw-fill','osw-outline','processing-domain-outline','deep-reference-outline','atl24-points'])if(map.getLayer(layer))map.moveLayer(layer);
 refreshRasterNote();
});
bathymetrix.clearRasterLayers=()=>perform(()=>{for(const id of rasterIds.values()){if(map.getLayer(id))map.removeLayer(id);if(map.getSource(id))map.removeSource(id);}rasterIds.clear();rasterNotes.clear();rasterVisibility.clear();refreshRasterNote();});
bathymetrix.setWater=geometry=>perform(()=>vectorGeometry('water-polygon',geometry,polygonStyle.water,true));
bathymetrix.setDomain=geometry=>perform(()=>vectorGeometry('processing-domain',geometry,'#ef7e22',false));
bathymetrix.setLayerVisibility=(key,kind,visible)=>perform(()=>{
 let ids=[];
 if(kind==='raster'){ids=[rasterId(key)];rasterVisibility.set(key,visible);}
 else if(kind==='basemap')ids=(window.STYLE_SEED.layers||[]).map(v=>v.id);
 else ids=({study:['study-outline'],osw:['osw-fill','osw-outline'],water:['water-polygon-fill','water-polygon-outline'],domain:['processing-domain-outline'],deep:['deep-reference-outline'],points:['atl24-points'],controls:['control-points'],validation:['validation-points'],noaa:['noaa-cells-fill','noaa-cells-outline']})[kind]||[];
 for(const id of ids)if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?(kind==='basemap'?((window.STYLE_SEED.layers||[]).find(v=>v.id===id)?.layout?.visibility||'visible'):'visible'):'none');
 if(kind==='raster')refreshRasterNote();
 if(kind==='points')document.querySelector('#point-legend').hidden=!visible;
 if(kind==='osw')document.querySelector('#osw-key').hidden=!visible;
 if(kind==='deep')document.querySelector('#deep-reference-key').hidden=!visible;
});

function cancelDraw(){bridge?.toolMode(identifyMode?"identify":"pan");draw=false;vertices=[];map.doubleClickZoom.enable();map.getCanvas().style.cursor=identifyMode?infoCursor:"";document.querySelector("#help").hidden=true;if(map.getSource("draft"))map.getSource("draft").setData({type:"FeatureCollection",features:[]});}
function classifyMapError(raw){
 const msg=String(raw||"Unknown basemap error");
 const low=msg.toLowerCase();
 if(low.includes("webgl")||low.includes("opengl")||low.includes("bindtocurrentsequence")||low.includes("gl_vendor")||low.includes("gpu")||low.includes("context"))return {kind:"webgl_failed",message:"WebGL rendering is unavailable in the embedded browser ("+msg+")."};
 if(low.includes("style")||low.includes("source")||low.includes("cors")||low.includes("json"))return {kind:"style_failed",message:"Vector basemap style or resource failed to load ("+msg+")."};
 if(low.includes("fetch")||low.includes("network")||low.includes("internet")||low.includes("timeout")||low.includes("err_"))return {kind:"network_failed",message:"Basemap network request failed ("+msg+")."};
 return {kind:"style_failed",message:msg};
}
function reportMapError(kind,message){
 const payload=JSON.stringify({kind,message});
 if(bridge&&typeof bridge.errorPayload==="function")bridge.errorPayload(payload);
 else if(bridge&&typeof bridge.error==="function")bridge.error(message);
}
function checkWebglSupport(){
 try{
  const c=document.createElement("canvas");
  const gl=c.getContext("webgl2")||c.getContext("webgl")||c.getContext("experimental-webgl");
  return !!gl;
 }catch(_e){return false;}
}
new QWebChannel(qt.webChannelTransport,async channel=>{
 bridge=channel.objects.bridge;
 if(!checkWebglSupport()){
  const msg="WebGL context could not be initialized in QtWebEngine.";
  reportMapError("webgl_failed",msg);
  document.querySelector("#help").hidden=false;
  document.querySelector("#help").textContent=msg;
  return;
 }
 try {await maplibregl.setRTLTextPlugin(new URL("rtl-text.js",location.href).href,false);}catch(error){reportMapError("style_failed","RTL text support: "+error.message);}
 let style=window.STYLE_SEED;

 try{
   map=new maplibregl.Map({container:"map",style:localizedStyle(style),center:[33,26],zoom:4,maxZoom:19,
       attributionControl:false,renderWorldCopies:false,dragRotate:false,pitchWithRotate:false,preserveDrawingBuffer:true});
   map.touchZoomRotate.disableRotation();
   map.addControl(new maplibregl.ScaleControl({maxWidth:140,unit:"metric"}),"bottom-left");
   map.addControl({onAdd(){const label=document.createElement("div");label.className="maplibregl-ctrl map-scale-label";label.textContent=interfaceLabels.mapScale||"Map Scale";return label;},onRemove(){}},"bottom-left");
   map.on("load",()=>{loaded=true;for(const fn of pending)fn();pending=[];bridge.ready();});
   map.on("moveend",syncCamera);
   let lastError=0;
   map.on("error",event=>{
    if(Date.now()-lastError>10000){
     lastError=Date.now();
     const info=classifyMapError(event.error?.message||"Basemap data unavailable");
     reportMapError(info.kind,info.message);
    }
   });
   map.on("click",event=>{
      if(identifyMode){
       const points=map.getLayer('atl24-points')&&map.getLayoutProperty('atl24-points','visibility')!=='none'?map.queryRenderedFeatures([[event.point.x-5,event.point.y-5],[event.point.x+5,event.point.y+5]],{layers:['atl24-points']}).map(f=>({...f.properties,longitude:f.geometry.coordinates[0],latitude:f.geometry.coordinates[1]})):[];
       const rasters=[...rasterIds.keys()].filter(key=>{const id=rasterIds.get(key);return rasterVisibility.get(key)&&map.getLayer(id)&&map.getLayoutProperty(id,'visibility')!=='none';});
       const controls=map.getLayer('control-points')&&map.getLayoutProperty('control-points','visibility')!=='none'?map.queryRenderedFeatures([[event.point.x-5,event.point.y-5],[event.point.x+5,event.point.y+5]],{layers:['control-points']}).map(f=>f.properties):[];
       const validation=map.getLayer('validation-points')&&map.getLayoutProperty('validation-points','visibility')!=='none'?map.queryRenderedFeatures([[event.point.x-5,event.point.y-5],[event.point.x+5,event.point.y+5]],{layers:['validation-points']}).map(f=>f.properties):[];bridge.identify(JSON.stringify({coordinate:[event.lngLat.lng,event.lngLat.lat],points,rasters,controls,validation}));return;
      }
      if(!draw)return;const p=[event.lngLat.lng,event.lngLat.lat];
      if(!vertices.length || Math.abs(vertices.at(-1)[0]-p[0])+Math.abs(vertices.at(-1)[1]-p[1])>1e-10)vertices.push(p);
      renderDraft();
   });
   map.on("dblclick",event=>{if(!draw)return;event.preventDefault();if(drawMode==="profile"){if(vertices.length<2)return;const coordinates=[...vertices];cancelDraw();bridge.profile(JSON.stringify({type:"LineString",coordinates}));return;}if(vertices.length<3)return;const points=[...vertices,vertices[0]],mode=drawMode;cancelDraw();const payload=JSON.stringify({type:"Polygon",coordinates:[points]});if(mode==="deep_reference")bridge.deepReference(payload);else bridge.polygon(payload);});
   map.on("contextmenu",event=>{if(draw){event.preventDefault();cancelDraw();}});
 }catch(error){
   const info=classifyMapError(error?.message||error);
   reportMapError(info.kind,info.message);
   document.querySelector("#help").hidden=false;
   document.querySelector("#help").textContent=info.message;
 }
});

bathymetrix.removeRasterLayer=key=>perform(()=>{const id=rasterIds.get(key);if(!id)return;if(map.getLayer(id))map.removeLayer(id);if(map.getSource(id))map.removeSource(id);rasterIds.delete(key);rasterNotes.delete(key);rasterVisibility.delete(key);refreshRasterNote();});
bathymetrix.setNoaa=features=>perform(()=>{
 dataSource('noaa-cells',{type:'FeatureCollection',features});
 if(!map.getLayer('noaa-cells-fill'))map.addLayer({id:'noaa-cells-fill',type:'fill',source:'noaa-cells',paint:{'fill-color':'#a76bd6','fill-opacity':.10}});
 addLine('noaa-cells-outline','noaa-cells','#a76bd6',1.3);
 if(map.getLayer('atl24-points'))map.moveLayer('atl24-points');
 if(!map.__noaaClick){map.__noaaClick=true;map.on('click','noaa-cells-fill',e=>{if(draw||identifyMode||!e.features?.length)return;const p=e.features[0].properties;new maplibregl.Popup().setLngLat(e.lngLat).setText('NOAA '+p.month+' | Kd490: '+p.kd_490+' m-1 | ROI overlap: '+Number(p.overlap_area_m2).toFixed(0)+' m2').addTo(map);});}
});

bathymetrix.setPolygonStyle=(opacity,water,osw)=>perform(()=>{
 polygonStyle={opacity,water,osw};
 for(const [id,color] of [['water-polygon-fill',water],['osw-fill',osw]])if(map.getLayer(id)){map.setPaintProperty(id,'fill-color',color);map.setPaintProperty(id,'fill-opacity',opacity);}
});
bathymetrix.setLayerOrder=rows=>perform(()=>{
 displayOrder=rows;
 const groups={study:['study-outline'],osw:['osw-fill','osw-outline'],water:['water-polygon-fill','water-polygon-outline'],points:['atl24-points'],controls:['control-points'],validation:['validation-points'],deep:['deep-reference-outline'],noaa:['noaa-cells-fill','noaa-cells-outline']};
 for(const row of rows){
  const ids=row.kind==='basemap'?(window.STYLE_SEED.layers||[]).map(v=>v.id):(row.kind==='raster'?[rasterIds.get(row.id)]:(groups[row.kind]||[]));
  for(const id of ids)if(id&&map.getLayer(id))map.moveLayer(id);
 }
 for(const id of ['draft-fill','draft-line','draft-vertices'])if(map.getLayer(id))map.moveLayer(id);refreshRasterNote();
});

document.addEventListener?.("keydown",event=>{if(event.key==="Escape"){if(identifyMode)bathymetrix.setIdentify(false);else if(draw)cancelDraw();}});

bathymetrix.setIdentifyLocation=point=>perform(()=>{
 if(!identifyMode)point=null; // Plot/profile callbacks must never enable the Info marker.
 dataSource('identify-location',{type:'FeatureCollection',features:point?[{type:'Feature',properties:{},geometry:{type:'Point',coordinates:point}}]:[]});
 if(!map.getLayer('identify-location'))map.addLayer({id:'identify-location',type:'circle',source:'identify-location',paint:{'circle-radius':6,'circle-color':'#ffffff','circle-opacity':.15,'circle-stroke-color':'#176fc0','circle-stroke-width':2}});
 map.moveLayer('identify-location');
});

bathymetrix.setControls=features=>perform(()=>{
 dataSource('control-points',{type:'FeatureCollection',features});
 if(!map.getLayer('control-points'))map.addLayer({id:'control-points',type:'circle',source:'control-points',paint:{'circle-radius':5,'circle-color':'#ed8b23','circle-stroke-color':'#ffffff','circle-stroke-width':1}});
 map.moveLayer('control-points');
});


// Shared Profile and external observations are display-only sources.
bathymetrix.setValidation=features=>perform(()=>{
 dataSource('validation-points',{type:'FeatureCollection',features});
 if(!map.getLayer('validation-points'))map.addLayer({id:'validation-points',type:'circle',source:'validation-points',paint:{'circle-radius':4.5,'circle-color':'#237d58','circle-stroke-color':'white','circle-stroke-width':1}});
 map.moveLayer('validation-points');
});
bathymetrix.setProfile=(geometry,band)=>perform(()=>{
 dataSource('profile-line',{type:'FeatureCollection',features:geometry?[{type:'Feature',geometry,properties:{}}]:[]});addLine('profile-line-outline','profile-line','#a64da4',2);
 dataSource('profile-band',{type:'FeatureCollection',features:band?[{type:'Feature',geometry:band,properties:{}}]:[]});
 if(!map.getLayer('profile-band-fill'))map.addLayer({id:'profile-band-fill',type:'fill',source:'profile-band',paint:{'fill-color':'#a64da4','fill-opacity':.08}});
 map.moveLayer('profile-line-outline');
 const endpoints=geometry?[{type:'Feature',properties:{name:'A'},geometry:{type:'Point',coordinates:geometry.coordinates[0]}},{type:'Feature',properties:{name:'B'},geometry:{type:'Point',coordinates:geometry.coordinates.at(-1)}}]:[];
 dataSource('profile-endpoints',{type:'FeatureCollection',features:endpoints});
 if(!map.getLayer('profile-endpoints'))map.addLayer({id:'profile-endpoints',type:'symbol',source:'profile-endpoints',layout:{'text-field':['get','name'],'text-size':14,'text-offset':[0,-1]},paint:{'text-color':'#663d82','text-halo-color':'white','text-halo-width':2}});
 map.moveLayer('profile-endpoints');
});

// UI labels only; scientific values, layer sources and attribution are unchanged.
let interfaceLabels={};
bathymetrix.setInterfaceLabels=labels=>{interfaceLabels=labels||{};perform(()=>{
 const scale=document.querySelector('.map-scale-label');if(scale)scale.textContent=interfaceLabels.mapScale||'Map Scale';
 for(const [id,key] of [['#osw-key','osw'],['#deep-reference-key','deep']]){const el=document.querySelector(id);if(el?.lastChild?.nodeType===3)el.lastChild.textContent=interfaceLabels[key]||el.lastChild.textContent;}
});};
