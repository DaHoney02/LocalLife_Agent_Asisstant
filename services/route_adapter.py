from tools.transportation import route_planning


def amap_route_adapter(
    origin: str,
    destination: str,
    origin_city_code: str,
    dest_city_code: str,
) -> dict:
    """将高德路线规划 Tool 适配为普通函数。"""

    return route_planning.invoke({
        "origin": origin,
        "destination": destination,
        "origin_city_code": origin_city_code,
        "dest_city_code": dest_city_code,
    })