import os
from typing import Annotated, Any

import requests
from dotenv import find_dotenv, load_dotenv
from langchain_core.tools import tool


@tool
def route_planning(
    origin: Annotated[
        str,
        "出发点经纬度，格式为经度,纬度"
    ],
    destination: Annotated[
        str,
        "目的地经纬度，格式为经度,纬度"
    ],
    origin_city_code: Annotated[
        str,
        "出发点所在城市编码"
    ],
    dest_city_code: Annotated[
        str,
        "目的地所在城市编码"
    ],
) -> dict[str, Any]:
    """高德地图公共交通路线规划工具。

    返回交通距离、出租车费用和公共交通方案。
    距离单位为米，时间单位为秒，费用单位为元。
    """

    load_dotenv(find_dotenv())

    amap_key = os.getenv("AMAP_API_KEY")

    if not amap_key:
        raise ValueError("未配置 AMAP_API_KEY")

    if not origin or not destination:
        raise ValueError("出发点和目的地不能为空")

    url = (
        "https://restapi.amap.com/v3/direction/transit/integrated"
    )

    params = {
        "key": amap_key,
        "origin": origin,
        "destination": destination,
        "city": origin_city_code,
        "cityd": dest_city_code,
    }

    try:
        response = requests.get(
            url,
            params=params,
            timeout=10,
        )

        response.raise_for_status()

        result = response.json()

    except requests.RequestException as exc:

        raise RuntimeError(
            f"高德路线请求失败：{exc}"
        ) from exc

    if result.get("status") != "1":

        raise RuntimeError(
            f"高德路线规划失败："
            f"{result.get('info', '未知错误')}"
        )

    route = result.get("route")

    if not route:
        raise RuntimeError("高德未返回有效路线数据")

    transit_options = []

    for item in route.get("transits", []):

        transit_options.append({
            "cost": item.get("cost"),
            "duration": item.get("duration"),
            "walking_distance": item.get("walking_distance"),
        })

    return {
        "origin": route.get("origin"),
        "destination": route.get("destination"),
        "walking_distance": route.get("distance"),
        "taxi_cost": (
            route.get("taxi_cost")
            if route.get("taxi_cost") != "0"
            else None
        ),
        "public_transport_options_list": transit_options,
    }