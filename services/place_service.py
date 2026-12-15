from typing import Callable, Any

from schemas.place import PlaceCandidate


class PlaceSearchService:
    """生活服务地点搜索与结果处理服务"""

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
    def normalize(
        poi: dict[str, Any],
        keyword: str,
        task_index: int,
    ) -> PlaceCandidate | None:
        """将高德 POI 数据转换为统一结构"""

        place_id = poi.get("id")
        name = poi.get("name")

        if not place_id or not name:
            return None

        distance = poi.get("distance")

        try:
            distance = (
                int(distance)
                if distance not in (None, "")
                else None
            )
        except (ValueError, TypeError):
            distance = None

        return PlaceCandidate(
            place_id=str(place_id),
            name=str(name),
            address=poi.get("address"),
            location=poi.get("location"),
            distance=distance,
            category=poi.get("type"),
            tel=poi.get("tel"),
            matched_keyword=keyword,
            task_index=task_index,
        )

    def filter_places(
        self,
        places: list[PlaceCandidate],
    ) -> list[PlaceCandidate]:
        """过滤并排序地点"""

        filtered = []

        for place in places:

            if (
                place.distance is not None
                and place.distance > self.max_distance
            ):
                continue

            filtered.append(place)

        filtered.sort(
            key=lambda item: (
                item.distance is None,
                item.distance or float("inf"),
            )
        )

        return filtered[:self.max_results]

    @staticmethod
    def deduplicate(
        places: list[PlaceCandidate],
    ) -> list[PlaceCandidate]:
        """
        按照 POI ID 和任务索引去重。

        同一个 POI 可以关联多个不同任务。
        """

        unique = {}

        for place in places:

            key = (
                place.place_id,
                place.task_index,
            )

            if key not in unique:
                unique[key] = place

        return list(unique.values())

    def search_for_tasks(
        self,
        tasks: list[dict[str, Any]],
        start_location: str | None = None,
    ) -> list[dict[str, Any]]:

        all_candidates = []

        for index, task in enumerate(tasks):

            keyword = task.get("keyword")

            location = (
                task.get("location")
                or start_location
            )

            if not keyword:
                continue

            raw_result = self.search_func(
                keyword,
                location,
            )

            if not raw_result:
                continue

            if isinstance(raw_result, dict):
                pois = raw_result.get("pois", [])
            else:
                pois = raw_result

            candidates = []

            for poi in pois:

                place = self.normalize(
                    poi=poi,
                    keyword=keyword,
                    task_index=index,
                )

                if place:
                    candidates.append(place)

            candidates = self.filter_places(candidates)

            all_candidates.extend(candidates)

        all_candidates = self.deduplicate(
            all_candidates
        )

        return [
            place.model_dump(mode="json")
            for place in all_candidates
        ]