"""Explicit approved SR band schemas; no manufactured spectral channels."""
from dataclasses import dataclass
@dataclass(frozen=True)
class SensorSchema:
    name:str
    bands:tuple
    roles:dict
    resolution:int
    @property
    def features(self):return len(self.bands)+6
SENTINEL=SensorSchema('Sentinel-2',('B01','B02','B03','B04','B05','B06','B07','B08','B8A','B09','B11','B12'),dict(coastal='B01',blue='B02',green='B03',red='B04',nir='B08'),10)
LANDSAT=SensorSchema('Landsat',tuple('SR_B'+str(i) for i in range(1,8)),dict(coastal='SR_B1',blue='SR_B2',green='SR_B3',red='SR_B4',nir='SR_B5'),30)
def sensor_schema(name):
    if name in ('Sentinel','Sentinel-2'):return SENTINEL
    if name in ('Landsat','Landsat 8','Landsat 9','Landsat (local composites)'):return LANDSAT
    raise ValueError('Supported sensors:Sentinel-2 or Landsat8/9')
def schema_from_bands(bands):
    for schema in (SENTINEL,LANDSAT):
        if tuple(bands)==schema.bands:return schema
    raise ValueError('Band identities/order do not match an approved sensor schema')
