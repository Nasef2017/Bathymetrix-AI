"""HTTPS transport for the public data services supported by Bathymetrix-AI.

Validate each destination before sending a request, including redirect hops.
Authentication traffic uses its separate stricter SlideRule transport.
"""
from urllib.parse import urlsplit
import re
import urllib.request

DATA_HOSTS = frozenset(('earth.gsfc.nasa.gov', 'planetarycomputer.microsoft.com',
                        'earth-search.aws.element84.com', 'oceanwatch.pifsc.noaa.gov',
                        'tiles.openfreemap.org'))
DATA_SUFFIXES = ('.blob.core.windows.net', '.s3.amazonaws.com')


def validate_https(url, hosts=None):
    if not isinstance(url, str) or any(ord(c) <= 32 or ord(c) == 127 for c in url) or '\\' in url:
        raise ValueError('Malformed public-data URL')
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or not host or parsed.username is not None or parsed.password is not None or parsed.port not in (None, 443) or parsed.fragment:
        raise ValueError('Public data requires an HTTPS URL without user credentials or fragments')
    allowed = host in (hosts if hosts is not None else DATA_HOSTS)
    if hosts is None:
        allowed = allowed or any(host.endswith(suffix) for suffix in DATA_SUFFIXES) or host == 's3.amazonaws.com' or bool(re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.s3[.-][a-z0-9-]+\.amazonaws\.com', host))
    if not allowed:
        raise ValueError('Unsupported public-data host')
    return url


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts=None):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_https(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(request, timeout=30, *, hosts=None):
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    validate_https(url, hosts)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), CheckedRedirect(hosts))
    return opener.open(request, timeout=timeout)


def data_session():
    import requests

    class CheckedSession(requests.Session):
        def send(self, request, **kwargs):
            validate_https(request.url)
            if kwargs.get('verify') is False:
                raise ValueError('TLS certificate verification cannot be disabled')
            return super().send(request, **kwargs)

        def get_redirect_target(self, response):
            target = super().get_redirect_target(response)
            if target:
                from urllib.parse import urljoin
                validate_https(urljoin(response.url, target))
            return target

    session = CheckedSession()
    # Public endpoints never need .netrc credentials or injected proxy credentials.
    session.trust_env = False
    session.headers['User-Agent'] = 'Bathymetrix-AI/9.0 (QGIS)'
    return session
