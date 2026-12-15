import os
from langchain_core.tools import tool
from typing import Annotated, List, Dict
import requests
from dotenv import load_dotenv, find_dotenv

@tool
def get_location_coordinate(
        location: Annotated[str, "要获取经纬度的地点名称"],
        city: Annotated[str, "要获取经纬度的地点所在的城市名称，必须是地级市，不能是县级市或村镇。如果能确定的话填写，不能确定可以不填"] = ""
) -> Dict[str, str]:
    """位置获取工具。
    根据地点名称和城市名称获取该地点的经纬度。
    由于可能存在同名地点，所以返回的是一个包含所有同名地点详细地址和经纬度的列表
    """

    load_dotenv(find_dotenv())

    amap_key = os.getenv("AMAP_API_KEY")
    if not amap_key:
        raise ValueError("未配置AMAP_API_KEY")
    if not location or not location.strip():
        raise  ValueError("地点名称不能为空")

    params={
        "key":amap_key,
        "address":location.strip(),
        "city":city.strip()
    }
    base_url = "https://restapi.amap.com/v3/geocode/geo?"
    try:
        response=requests.get(
            base_url,
            params=params,
            timeout=10
        )
        response.raise_for_status()
        result=response.json()

    except requests.RequestException as exc:
        raise RuntimeError(f"高德地理编码请求失败：{exc}") from  exc

    if result.get("status")!="1":
        raise RuntimeError(f"地理编码失败：{result.get('info','未知错误')}")

    locations=[]

    for item in result.get("geocodes", []):
        coordinate = item.get("location")

        if not coordinate:
            continue

        locations.append({
            "address": item.get("formatted_address"),
            "location": coordinate,
            "citycode": item.get("citycode"),
            "adcode": item.get("adcode"),
        })
    return {
        "status": "success" if locations else "not_found",
        "count": len(locations),
        "locations": locations,
    }



# test the tool
if __name__ == "__main__":
    a = get_location_coordinate.invoke({"location": "岳阳楼", "city": "岳阳"})
    print(a)

