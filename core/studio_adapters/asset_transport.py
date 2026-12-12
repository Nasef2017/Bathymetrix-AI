"""Public S3 transport and in-memory Azure SAS reuse; never persist credentials."""
import datetime as dt
import math
import re
import threading
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse,urlunparse,quote,parse_qs

_LOCK=threading.RLock()
_TOKENS={}
_COOLDOWNS={}

class AccessRateLimited(RuntimeError):
    def __init__(self,seconds):
        self.retry_after=max(1,math.ceil(seconds))
        super().__init__(f"Microsoft data access is rate limited. Retry after {self.retry_after} seconds. Existing cached files are retained.")

def http_asset_url(url):
    parsed=urlparse(url)
    if parsed.scheme=="s3":
        bucket=parsed.netloc
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]",bucket):raise ValueError("Invalid S3 bucket")
        if not parsed.path.strip("/"):raise ValueError("S3 asset key is missing")
        path=quote(parsed.path,safe="/-._~%")
        host="s3.amazonaws.com" if "." in bucket else bucket+".s3.amazonaws.com"
        return "https://"+host+("/"+bucket if "." in bucket else "")+path
    from ...infrastructure.secure_http import validate_https
    return validate_https(url)

def _expiry(payload,token):
    value=payload.get("msft:expiry") or payload.get("expiry")
    if not value:value=parse_qs(token).get("se",[None])[0]
    if not value:return None
    try:
        result=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        return result.replace(tzinfo=dt.timezone.utc) if result.tzinfo is None else result
    except (TypeError,ValueError):return None

def _retry_after(header):
    try:return max(1,float(header))
    except (TypeError,ValueError):
        try:return max(1,(parsedate_to_datetime(header)-dt.datetime.now(dt.timezone.utc)).total_seconds())
        except (TypeError,ValueError,OverflowError):return 60.

def sign_asset(url,http):
    resolved=http_asset_url(url);p=urlparse(resolved)
    if not p.hostname or not p.hostname.endswith(".blob.core.windows.net"):return resolved
    account=p.hostname.split(".")[0];container=p.path.strip("/").split("/")[0]
    endpoint=f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{account}/{container}"
    # Serialize token acquisition so preview and downloader workers share one valid token.
    with _LOCK:
        now=dt.datetime.now(dt.timezone.utc)
        saved=_TOKENS.get(endpoint)
        if saved and (saved[1]-now).total_seconds()>60:
            return urlunparse(p._replace(query=saved[0]))
        wait=_COOLDOWNS.get(endpoint,0)-time.monotonic()
        if wait>0:raise AccessRateLimited(wait)
        response=http.get(endpoint,timeout=(10,30))
        if response.status_code==429:
            seconds=_retry_after(response.headers.get("Retry-After"))
            _COOLDOWNS[endpoint]=time.monotonic()+seconds
            raise AccessRateLimited(seconds)
        response.raise_for_status();payload=response.json();token=payload["token"].lstrip("?")
        expiry=_expiry(payload,token)
        if expiry and (expiry-now).total_seconds()<=60:raise RuntimeError("Provider returned an expired/expiring access token; retry later.")
        if expiry:_TOKENS[endpoint]=(token,expiry)
        _COOLDOWNS.pop(endpoint,None)
        return urlunparse(p._replace(query=token))
