"""Top-level station sign-in for the camera's native dashboard."""

import re
from urllib.parse import parse_qsl

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import HTMLResponse, RedirectResponse, Response

from classes.api_security_types import APIPrincipal
from classes.api_v1_auth_routes import _record_auth_route_audit, _set_session_cookie
from classes.api_v1_paths import (
    API_V1_CAMERA_SIGN_IN_PATH, API_V1_CAMERA_SIGN_IN_CALLBACK_PATH, API_V1_CAMERA_SIGN_IN_FINISH_PATH,
)
from classes.camera_sign_in import CameraSignInConflict, CameraSignInError, FLOW_SECONDS, OPAQUE


SIGN_IN_PATHS = {API_V1_CAMERA_SIGN_IN_PATH, API_V1_CAMERA_SIGN_IN_CALLBACK_PATH, API_V1_CAMERA_SIGN_IN_FINISH_PATH}
_PREFIX = "/pixeagle-api"
_CALLBACK = _PREFIX + API_V1_CAMERA_SIGN_IN_CALLBACK_PATH
_FINISH = _PREFIX + API_V1_CAMERA_SIGN_IN_FINISH_PATH
_COOKIE = "__Host-pixeagle-station-sign-in"
_MAX_CALLBACK_BYTES = 4096
_CODE = re.compile(r"[A-Za-z0-9_-]{32,128}")
_NO_STORE = {"Cache-Control": "no-store"}
_HTML_HEADERS = {**_NO_STORE, "Content-Security-Policy": "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"}


def browser_origin_allowed(service, request, path):
    host = request.headers.getlist("host")
    origins = request.headers.getlist("origin")
    if host != [service.camera.authority] or request.url.query or request.headers.get("authorization") is not None:
        return False
    method = request.method.upper()
    if path == API_V1_CAMERA_SIGN_IN_CALLBACK_PATH and method == "POST":
        approval = service.camera.sign_in_approval()
        return approval is not None and origins == [approval[0].station_origin]
    if path == API_V1_CAMERA_SIGN_IN_PATH and method == "HEAD":
        return not origins and request.headers.get("cookie") is None
    if method == "GET" and path in {API_V1_CAMERA_SIGN_IN_PATH, API_V1_CAMERA_SIGN_IN_FINISH_PATH}:
        return (origins in ([], [service.camera.origin]) and request.headers.get("sec-fetch-mode", "navigate") == "navigate"
                and (path != API_V1_CAMERA_SIGN_IN_FINISH_PATH
                     or request.headers.get("sec-fetch-site", "same-origin") in {"same-origin", "none"}))
    return False


def _failure(*, conflict=False, status_code=400):
    title = "PixEagle is already signed in" if conflict else "PixEagle sign-in could not finish"
    message = ("Open PixEagle to keep using the current account. To switch to MDS Viewer, "
               "sign out in PixEagle, then open the link again from MDS."
               if conflict else "Return to MDS and open PixEagle again.")
    link = "Open PixEagle" if conflict else "Sign in to PixEagle"
    response = HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name='viewport' content='width=device-width, initial-scale=1'>"
                            f"<title>{title}</title><h1>{title}</h1><p>{message}</p>"
                            f"<a href='/pixeagle/'>{link}</a>",
                            status_code=status_code, headers=_HTML_HEADERS)
    _clear_flow_cookie(response)
    return response


def _clear_flow_cookie(response):
    response.delete_cookie(_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


async def camera_sign_in_capability(owner, request: Request):
    service = getattr(owner, "camera_sign_in", None)
    if service is None or not await run_in_threadpool(service.eligible):
        return Response(status_code=404, headers=_NO_STORE)
    return Response(status_code=204, headers={**_NO_STORE, "X-PixEagle-Sign-In": "1"})


async def begin_camera_sign_in(owner, request: Request):
    service = getattr(owner, "camera_sign_in", None)
    if service is None:
        return _failure(status_code=404)
    try:
        cookie, location = await service.start(_CALLBACK)
    except CameraSignInError:
        return _failure(status_code=409)
    response = RedirectResponse(location, status_code=303, headers=_NO_STORE)
    response.set_cookie(_COOKIE, cookie, max_age=FLOW_SECONDS, path="/", secure=True, httponly=True, samesite="none")
    return response


async def _callback_fields(request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise ValueError("Invalid callback form")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > _MAX_CALLBACK_BYTES:
            raise ValueError("Callback form exceeds its limit")
    fields = dict(parse_qsl(body.decode("ascii"), strict_parsing=True, errors="strict", max_num_fields=2))
    if set(fields) != {"code", "state"} or not _CODE.fullmatch(fields["code"]) or not OPAQUE.fullmatch(fields["state"]):
        raise ValueError("Invalid callback form")
    return fields


async def camera_sign_in_callback(owner, request: Request):
    service = getattr(owner, "camera_sign_in", None)
    if service is None:
        return _failure(status_code=404)
    cookie = request.cookies.get(_COOKIE, "")
    if not OPAQUE.fullmatch(cookie):
        return _failure()
    try:
        fields = await _callback_fields(request)
        attempt = service.take_attempt(cookie, fields["state"], request.headers.get("origin"))
        finish = await service.exchange(attempt, fields["code"], _CALLBACK)
    except (ValueError, ClientDisconnect):
        return _failure()
    # A new same-origin navigation gets the native Lax cookie before issuing a viewer session.
    response = HTMLResponse(f"<!doctype html><meta charset=utf-8><title>PixEagle</title>"
                            f"<meta http-equiv=refresh content='0;url={_FINISH}'>"
                            f"<a href='{_FINISH}'>Continue to PixEagle</a>", headers=_HTML_HEADERS)
    response.set_cookie(_COOKIE, finish, max_age=30, path="/", secure=True, httponly=True, samesite="lax")
    return response


async def finish_camera_sign_in(owner, request: Request):
    service = getattr(owner, "camera_sign_in", None)
    if service is None:
        return _failure(status_code=404)
    cookie = request.cookies.get(_COOKIE, "")
    if not OPAQUE.fullmatch(cookie):
        return _failure()
    try:
        session, created = await service.finish(cookie, request.headers.get("cookie"))
    except CameraSignInConflict:
        return _failure(conflict=True, status_code=409)
    except CameraSignInError:
        return _failure()
    principal = APIPrincipal.session(username=session.username, role=session.role, session_id=session.session_id)
    if not _record_auth_route_audit(owner, request=request, event_type="api.auth.camera_sign_in", outcome="allowed",
                                    reason="station_viewer", path=API_V1_CAMERA_SIGN_IN_FINISH_PATH,
                                    status_code=303, principal=principal):
        if created:
            owner.api_auth_runtime.revoke_session_id(session.session_id)
            await service.sign_out(session.delegation)
        return _failure(status_code=503)
    response = RedirectResponse("/pixeagle/", status_code=303, headers=_NO_STORE)
    if created:
        _set_session_cookie(owner, response, session)
    _clear_flow_cookie(response)
    return response
