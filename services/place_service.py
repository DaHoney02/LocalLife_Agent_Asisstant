from typing import Any, Callable

from schemas.place import PlaceCandidate


class PlaceSearchService:
    """生活服务地点搜索与候选地点处理服务。"""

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

        if distance is not None and distance < 0:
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
            citycode=poi.get("citycode"),
            adcode=poi.get("adcode"),
        )

    def filter_places(
        self,
        places: list[PlaceCandidate],
    ) -> list[PlaceCandidate]:

        filtered = [
            place
            for place in places
            if (
                place.distance is None
                or place.distance <= self.max_distance
            )
        ]

        filtered.sort(
            key=lambda place: (
                place.distance is None,
                place.distance if place.distance is not None else float("inf"),
            )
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
        start_location: str | None = None,
    ) -> list[dict[str, Any]]:

        all_candidates = []

        for index, task in enumerate(tasks):
            keyword = task.get("keyword")

            # 优先使用任务指定地点，否则使用用户起点。
            search_location = (
                task.get("location")
                or start_location
                or ""
            )

            if not keyword:
                continue

            raw_result = self.search_func(
                keyword,
                search_location,
            )

            if not raw_result:
                continue

            if isinstance(raw_result, dict):
                pois = raw_result.get("pois", [])
            elif isinstance(raw_result, list):
                pois = raw_result
            else:
                raise TypeError("POI 搜索结果必须是字典或列表")

            candidates = []

            for poi in pois:
                if not isinstance(poi, dict):
                    continue

                place = self.normalize(
                    poi=poi,
                    keyword=keyword,
                    task_index=index,
                )

                if place:
                    candidates.append(place)

            candidates = self.filter_places(candidates)
            all_candidates.extend(candidates)

        all_candidates = self.deduplicate(all_candidates)

        return [
            place.model_dump(mode="json")
            for place in all_candidates
        ]