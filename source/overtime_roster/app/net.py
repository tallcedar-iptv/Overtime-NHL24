"""HTTPS for the app's own calls: Windows' trusted certificates plus Mozilla's list (certifi, which the exe carries).

A PC can lack the root a site's certificate chains to. A browser asks Windows to fetch a missing root; Python does not,
so without Mozilla's list a call fails on such a PC while the browser opens the same address. Every request the app makes
goes through `request` and `urlopen`. Nothing calls them at the app's start.
"""
import socket
import ssl
import urllib.error
import urllib.request

from .. import USER_AGENT

_tls = None
_certifi = False


def tls_context():
    """Windows' trusted certificates, plus Mozilla's list when certifi is there."""
    global _tls, _certifi
    if _tls is None:
        ctx = ssl.create_default_context()
        try:
            import certifi
            ctx.load_verify_locations(certifi.where())
            _certifi = True
        except Exception:
            pass
        _tls = ctx
    return _tls


def certifi_loaded():
    """True when Mozilla's list is in the context (the exe's selftest checks it)."""
    tls_context()
    return _certifi


def request(url, headers=None):
    """A urllib Request that says only what the app is (USER_AGENT), nothing about the player."""
    return urllib.request.Request(url, headers={'User-Agent': USER_AGENT, **(headers or {})})


def urlopen(req, timeout):
    """`urllib.request.urlopen` with `tls_context()` for an https address."""
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    return urllib.request.urlopen(req, timeout=timeout,  # noqa: S310 (callers pass their own fixed bases)
                                  context=tls_context() if url.startswith('https:') else None)


NAME_WORDS = ('getaddrinfo failed', 'name or service not known', 'nodename nor servname', 'name resolution',
              'no address associated with hostname')


def name_failed(err):
    """True when `err` (an exception, or a URLError around one) is a failed name lookup (DNS): the server's name did
    not turn into an address on this PC, so nothing reached the server."""
    reason = getattr(err, 'reason', err) if isinstance(err, urllib.error.URLError) else err
    return isinstance(reason, socket.gaierror) or any(w in str(err).lower() for w in NAME_WORDS)


def certificate_failed(err):
    """True when `err` (an exception, or a URLError around one) is a failed certificate check."""
    reason = getattr(err, 'reason', err) if isinstance(err, urllib.error.URLError) else err
    return isinstance(reason, ssl.SSLCertVerificationError) or 'CERTIFICATE_VERIFY_FAILED' in str(err)
