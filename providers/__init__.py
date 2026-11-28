# -*- coding: utf-8 -*-
"""Data acquisition providers for Bathymetrix-AI ICESat-2 ATL24 Downloader."""

__all__ = [
    "ATL24FetchResult",
    "BaseATL24Provider",
    "SlideRuleProvider",
]


def __getattr__(name: str):
    if name in ("ATL24FetchResult", "BaseATL24Provider"):
        from . import base_atl24_provider
        return getattr(base_atl24_provider, name)
    if name == "SlideRuleProvider":
        from .sliderule_provider import SlideRuleProvider
        return SlideRuleProvider
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
