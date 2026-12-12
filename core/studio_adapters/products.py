"""Approved surface-reflectance collections; original encoded values are retained."""
PRODUCTS={"sentinel-2-l2a":"Sentinel-2 L2A · Surface Reflectance",
          "landsat-c2-l2":"Landsat Collection 2 Level-2 · Surface Reflectance"}
def product_label(item):return PRODUCTS.get(item.get("collection"),"Product level unverified")
def require_sr(item):
    if item.get("collection") not in PRODUCTS:raise ValueError("Surface Reflectance collection required. Search Sentinel-2 L2A or Landsat Collection 2 Level-2 again.")
    return product_label(item)
