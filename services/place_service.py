
import math
from typing import Any, Callable

from schemas.place import PlaceCandidate

class PlaceSearchService:
    """附近生活服务 POI 搜索与候选地点处理。"""

    def __init__(
        self,
        search_func: Callable,
        max_distance: int = 5000,
        max_results: int = 5,
    ):
        self.search_func = search_func
        self.max_distance = max_distance
        self.max_results = max_results

    @staticmethod
    def calculate_distance(
        point1: str,
        point2: str,
    ) -> int | None:
        """使用 Haversine 公式计算两点直线距离，单位米。"""

        try:
            lon1, lat1 = map(float, point1.split(","))
            lon2, lat2 = map(float, point2.split(","))

            if not (
                -180 <= lon1 <= 180
                and -180 <= lon2 <= 180
                and -90 <= lat1 <= 90
                and -90 <= lat2 <= 90
            ):
                return None

            radius = 6371000

            lat1 = math.radians(lat1)
            lat2 = math.radians(lat2)
            delta_lat = lat2 - lat1
            delta_lon = math.radians(lon2 - lon1)

            a = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(lat1)
                * math.cos(lat2)
                * math.sin(delta_lon / 2) ** 2
            )

            distance = 2 * radius * math.asin(
                math.sqrt(a)
            )

            return round(distance)

        except (ValueError, TypeError, AttributeError):
            return None

    @staticmethod
    def normalize(
        poi: dict[str, Any],
        keyword: str,
        task_index: int,
        task_id:str|None=None,
    ) -> PlaceCandidate | None:

        place_id = poi.get("id")
        name = poi.get("name")
        location = poi.get("location")

        if not place_id or not name or not location:
            return None

        # 联系方式标准化
        tel = poi.get("tel")

        if isinstance(tel, list):
            tel = ";".join(
                str(item) for item in tel if item
            ) or None
        elif not tel:
            tel = None
        else:
            tel = str(tel)

        # 距离由搜索中心点重新计算，避免依赖空 distance 字段
        return PlaceCandidate(
            place_id=str(place_id),
            name=str(name),
            address=poi.get("address"),
            location=location,
            distance=None,
            category=poi.get("type"),
            tel=tel,
            matched_keyword=keyword,
            task_index=task_index,
            citycode=poi.get("citycode"),
            adcode=poi.get("adcode"),
            task_id=task_id,
        )

    def filter_places(
        self,
        places: list[PlaceCandidate],
        center_coordinate: str,
    ) -> list[PlaceCandidate]:
        """根据真实直线距离筛选并排序。"""

        filtered = []

        for place in places:
            distance = self.calculate_distance(
                center_coordinate,
                place.location,
            )

            if distance is None:
                continue

            if distance > self.max_distance:
                continue

            filtered.append(
                place.model_copy(
                    update={"distance": distance}
                )
            )

        filtered.sort(
            key=lambda item: item.distance
        )

        return filtered[:self.max_results]

    @staticmethod
    def deduplicate(
        places: list[PlaceCandidate],
    ) -> list[PlaceCandidate]:

        unique = {}

        for place in places:
            key = (place.place_id, place.task_index)

            if key not in unique:
                unique[key] = place

        return list(unique.values())

    def search_for_tasks(
        self,
        tasks: list[dict[str, Any]],
        center_coordinate: str,
    ) -> list[dict[str, Any]]:
        """先搜索3公里，不足时扩大至5公里。"""

        if not center_coordinate:
            raise ValueError("缺少起点坐标，无法搜索附近地点")

        all_candidates = []

        for index, task in enumerate(tasks):
            keyword = task.get("keyword")

            if not keyword:
                continue

            candidates = []

            # 第一次搜索：3公里
            for radius in (3000, 5000):

                raw_result = self.search_func(
                    keyword,
                    center_coordinate,
                    radius,
                )

                if not isinstance(raw_result, dict):
                    raise TypeError("POI搜索结果格式异常")

                pois = raw_result.get("pois", [])

                if not isinstance(pois, list):
                    raise TypeError("POI列表格式异常")

                for poi in pois:
                    if not isinstance(poi, dict):
                        continue

                    place = self.normalize(
                        poi=poi,
                        keyword=keyword,
                        task_index=index,
                        task_id=task.get("task_id")
                    )

                    if place:
                        candidates.append(place)

                # 3公里内有至少3个有效地点，不再扩大搜索
                candidates = self.deduplicate(candidates)

                if len(candidates) >= 3:
                    break

            # 最终统一按5公里真实直线距离筛选
            candidates = self.filter_places(
                candidates,
                center_coordinate,
            )

            all_candidates.extend(candidates)

        all_candidates = self.deduplicate(all_candidates)

        return [
            place.model_dump(mode="json")
            for place in all_candidates
        ]

if __name__ == "__main__":
    def mock_search(keyword, coordinate, radius):
        return {
            "status": "success",
            "pois": [
                {
                    "id": "test001",
                    "name": "测试超市",
                    "address": "深圳市南山区",
                    "location": "113.935000,22.535000",
                    "tel": [],
                    "type": "超市",
                    "citycode": "0755",
                    "adcode": "440305",
                }
            ],
        }

    service = PlaceSearchService(
        search_func=mock_search,
    )

    results = service.search_for_tasks(
        tasks=[
            {"title": "超市买菜", "keyword": "超市"}
        ],
        center_coordinate="113.930478,22.533191",
    )

    for item in results:
        print(item)