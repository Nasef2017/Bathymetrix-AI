# -*- coding: utf-8 -*-
"""
providers/base_atl24_provider.py
Abstract acquisition interface producing normalized ATL24 observations + provenance.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict
import pandas as pd


@dataclass
class ATL24FetchResult:
    dataframe: pd.DataFrame
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseATL24Provider(ABC):
    provider_id: str = "base"
    display_name: str = "Base ATL24 Provider"

    @abstractmethod
    def available_releases(self) -> list:
        """Return confirmed ATL24 release strings supported by this provider."""

    @abstractmethod
    def fetch(
        self,
        *,
        aoi_info: Dict[str, Any],
        scenario: int,
        t0_utc: pd.Timestamp,
        t1_utc: pd.Timestamp,
        use_conf: bool,
        conf_threshold: float,
        requested_release: str,
        rgt: int = 0,
        cycle: int = 0,
        beam: str = "",
        temp_dir: str = "",
        feedback=None,
    ) -> ATL24FetchResult:
        """Execute acquisition and return standardized ATL24 observations."""
