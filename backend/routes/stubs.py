"""External device stubs — ultrasonic gauge & dock gate PLC return 501."""
from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route


async def ultrasonic_gauge_stub(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "ok": False,
            "device": "船体超声测厚仪",
            "message": "坞区未接入真实超声总线，本接口仅为占位",
        },
        status_code=501,
    )


async def dock_gate_plc_stub(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "ok": False,
            "device": "坞门PLC",
            "message": "坞门联锁由现场PLC托管，本接口不提供远程写闸",
        },
        status_code=501,
    )


stub_routes = [
    Route("/api/stubs/ultrasonic-gauge", ultrasonic_gauge_stub, methods=["GET", "POST"]),
    Route("/api/stubs/dock-gate-plc", dock_gate_plc_stub, methods=["GET", "POST"]),
]