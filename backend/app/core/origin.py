"""
Passbook has no login, so any page open in the same browser could reach it. This lets in
Passbook's own pages, the phone app and command-line tools, and keeps other websites out.
"""
import re
from typing import Optional, Tuple

from starlette.requests import Request

from app.core.config import settings

_LOCAL = {"127.0.0.1", "localhost", "[::1]"}
# Everything else is the website's own public files
_PRIVATE = ("/api/", "/docs", "/redoc", "/openapi.json")

SAFETY_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # Not "no-referrer": a form on our own pages would then send "Origin: null"
    "Referrer-Policy": "same-origin",
}


def refusal(request: Request) -> Optional[Tuple[int, str]]:
    """Why this request must go no further, as (status, message), or None to let it in."""
    # A web address someone else controls can be pointed at this computer, so the name
    # the browser asked for has to be one of ours
    hosts = request.headers.getlist("host")
    host = hosts[0].lower() if len(hosts) == 1 else ""
    name = re.sub(r":[0-9]{1,5}$", "", host)
    listed = {h.strip().lower() for h in settings.ALLOWED_HOSTS.split(",") if h.strip()}
    if name not in _LOCAL | listed:
        return 400, "Passbook does not answer to this address"

    own = {f"http://{host}"}
    if name in listed:
        # nginx ends HTTPS for these, so the browser says https whatever the app sees
        own = {f"https://{host}", f"{request.scope['scheme']}://{host}"}
    # Browsers add these headers and a page cannot change them. Other programs send neither.
    site = request.headers.get("sec-fetch-site", "none")
    origins = request.headers.getlist("origin")
    if site in ("same-origin", "none") and all(o.lower() in own for o in origins):
        return None

    path = request.scope["path"]
    changes = request.method not in ("GET", "HEAD", "OPTIONS")
    # Following a link here, not a frame or a script
    opens_page = (request.headers.get("sec-fetch-mode") == "navigate"
                  and request.headers.get("sec-fetch-dest") == "document")
    if changes or (path.startswith(_PRIVATE) and not opens_page):
        return 403, "Passbook does not accept this from another website"
    return None
