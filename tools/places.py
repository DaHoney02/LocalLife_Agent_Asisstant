import os
from typing import Annotated, Any

import requests
from dotenv import find_dotenv, load_dotenv
from langchain_core.tools import tool


@tool
def search_places(
    keyword: Annotated[str, "生活服务关键词，例如超市、药店、快递驿站"],
    city: Annotated[str, "搜索所在城市或区域，例如深圳、深圳南山区"] = "",
    page: Annotated[int, "当前页码"] = 1,
    page_size: Annotated[int, "每页返回结果数量，最大为25"] = 10,
) -> dict[str, Any]:
    """
高德地图 POI 文本搜索工具。

根据生活服务关键词和城市范围搜索 POI。
返回地点名称、地址、经纬度、类别等信息。

该接口不负责计算用户起点到 POI 的真实距离。
"""

    load_dotenv(find_dotenv())

    amap_key = os.getenv("AMAP_API_KEY")

    if not amap_key:
        raise ValueError("未配置 AMAP_API_KEY，请检查环境变量")

    if not keyword.strip():
        raise ValueError("搜索关键词不能为空")

    url = "https://restapi.amap.com/v3/place/text"

    params = {
        "key": amap_key,
        "keywords": keyword.strip(),
        "city": city.strip(),
        "citylimit": "false",
        "offset": min(max(page_size, 1), 25),
        "page": max(page, 1),
        "extensions": "all",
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
        raise RuntimeError(f"高德地图 POI 请求失败：{exc}") from exc

    if result.get("status") != "1":
        raise RuntimeError(
            f"高德地图 POI 搜索失败：{result.get('info', '未知错误')}"
        )

    pois = []

    for item in result.get("pois", []):
        pois.append({
            "id": item.get("id"),
            "name": item.get("name"),
            "address": item.get("address"),
            "location": item.get("location"),
            "distance": item.get("distance"),
            "type": item.get("type"),
            "tel": item.get("tel"),
            "citycode":item.get("citycode"),
            "adcode":item.get("adcode")
        })

    return {
        "status": "success",
        "count": len(pois),
        "pois": pois,
    }


# 测试工具
if __name__ == "__main__":
    print(search_places.args_schema.model_json_schema())

    result = search_places.invoke({
        "keyword": "超市",
        "city": "深圳南山区",
    })

    print(result)