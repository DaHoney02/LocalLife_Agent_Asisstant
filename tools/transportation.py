import os
import re
from typing import Annotated, Any

import requests
from dotenv import find_dotenv, load_dotenv
from langchain_core.tools import tool


COORDINATE_PATTERN = re.compile(
    r"^-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?$"
)


@tool
def route_planning(
    origin: Annotated[str, "出发点经纬度，格式 longitude,latitude"],
    destination: Annotated[str, "目的地经纬度，格式 longitude,latitude"],
    origin_city_code: Annotated[str, "出发城市编码"],
    dest_city_code: Annotated[str, "目的地城市编码"],
) -> dict[str, Any]:
    """高德公共交通路线规划，时间单位秒，距离单位米。"""

    load_dotenv(find_dotenv())

    amap_key = os.getenv("AMAP_API_KEY")
    if not amap_key:
        raise ValueError("未配置 AMAP_API_KEY")

    if not COORDINATE_PATTERN.fullmatch(origin or ""):
        raise ValueError("出发点坐标格式错误")

    if not COORDINATE_PATTERN.fullmatch(destination or ""):
        raise ValueError("目的地坐标格式错误")

    if not origin_city_code or not dest_city_code:
        raise ValueError("出发城市和目的地城市编码不能为空")

    params = {
        "key": amap_key,
        "origin": origin,
        "destination": destination,
        "city": origin_city_code,
        "cityd": dest_city_code,
    }

    try:
        response = requests.get(
            "https://restapi.amap.com/v3/direction/transit/integrated",
            params=params,
            timeout=10,
        )
        response.raise_for_status()
        result = response.json()

    except requests.RequestException as exc:
        raise RuntimeError(f"高德路线请求失败：{exc}") from exc

    if result.get("status") != "1":
        raise RuntimeError(
            f"高德路线规划失败：{result.get('info', '未知错误')}"
        )

    route = result.get("route") or {}

    options = []

    for item in route.get("transits", []):
        try:
            duration = int(item.get("duration"))
        except (TypeError, ValueError):
            continue

        options.append({
            "cost": item.get("cost"),
            "duration": duration,
            "walking_distance": item.get("walking_distance"),
        })

    return {
        "origin": origin,
        "destination": destination,
        "distance": route.get("distance"),
        "taxi_cost": route.get("taxi_cost"),
        "public_transport_options": options,
    }