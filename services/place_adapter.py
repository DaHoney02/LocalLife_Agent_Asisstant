
from tools.places import search_nearby_places


def amap_search_adapter(
    keyword: str,
    center_coordinate: str,
    radius: int = 3000,
):
    """将高德周边搜索 Tool 适配为普通 Python 函数。"""

    result = search_nearby_places.invoke({
        "keyword": keyword,
        "location": center_coordinate,
        "radius": radius,
    })

    if not isinstance(result, dict):
        raise TypeError("POI 搜索结果格式异常")

    if result.get("status") != "success":
        raise RuntimeError("POI 搜索未成功")

    return result
