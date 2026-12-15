from tools.locations import get_location_coordinate


def amap_geocode_adapter(
    address: str,
    city: str = "",
) -> dict:
    """高德地理编码适配器。"""

    result = get_location_coordinate.invoke({
        "location": address,
        "city": city,
    })

    if not isinstance(result, dict):
        raise TypeError("地理编码返回结果格式异常")

    if result.get("status") != "success":
        raise ValueError(f"无法识别起点地址：{address}")

    return result