from typing import Any, Callable


class RoutePlanningService:
    """多任务公共交通路线编排服务。"""

    def __init__(self, route_func: Callable):
        self.route_func = route_func

    @staticmethod
    def _get_best_option(options: list[dict]) -> dict | None:
        """选择预计耗时最短的公共交通方案。"""

        valid_options = []

        for option in options:
            try:
                duration = int(option.get("duration"))
            except (TypeError, ValueError):
                continue

            if duration < 0:
                continue

            valid_options.append({
                **option,
                "duration": duration,
            })

        if not valid_options:
            return None

        return min(
            valid_options,
            key=lambda item: item["duration"],
        )

    @staticmethod
    def _get_task_place(
        candidates: list[dict[str, Any]],
        task_index: int,
    ) -> dict | None:
        """获取任务对应的首选地点。"""

        matched = [
            item
            for item in candidates
            if item.get("task_index") == task_index
            and item.get("location")
        ]

        if not matched:
            return None

        # 地点搜索服务已按距离排序，这里取首选候选。
        return matched[0]

    def build_routes(
        self,
        tasks: list[dict[str, Any]],
        place_candidates: list[dict[str, Any]],
        start_location: str,
        start_coordinate: str,
        start_city_code: str,
    ) -> dict[str, Any]:

        if not start_coordinate:
            raise ValueError("起点坐标不能为空")

        if not start_city_code:
            raise ValueError("起点城市编码不能为空")

        current_coordinate = start_coordinate
        current_city_code = start_city_code

        route_segments = []
        execution_order = []
        warnings = []

        for task_index, task in enumerate(tasks):
            place = self._get_task_place(
                place_candidates,
                task_index,
            )
            # 不论路线是否成功，都保留任务本身。
            execution_order.append({
                "task_index": task_index,
                "task": task,
                "place": place,
            })

            if not place:
                warnings.append(
                    f"任务「{task.get('title', '未命名任务')}」"
                    "没有可用于路线规划的地点"
                )
                continue

            destination = place["location"]
            destination_city_code = place.get("citycode")

            if not destination_city_code:
                warnings.append(
                    f"地点「{place.get('name')}」缺少城市编码，"
                    "无法可靠计算公共交通路线"
                )
                continue
            try:
                route_result = self.route_func(
                    origin=current_coordinate,
                    destination=destination,
                    origin_city_code=current_city_code,
                    dest_city_code=destination_city_code,
                )

                options = route_result.get(
                    "public_transport_options",
                    [],
                )

                best_option = self._get_best_option(options)

                if best_option is None:
                    warnings.append(
                        f"任务「{task.get('title')}」未获取到有效公共交通方案"
                    )
                    duration_seconds = None
                else:
                    duration_seconds = best_option["duration"]

                route_segments.append({
                    "from_location": current_coordinate,
                    "to_location": destination,
                    "from_city_code": current_city_code,
                    "to_city_code": destination_city_code,
                    "from_task_index": current_task_index,
                    "task_index": task_index,
                    "task_title": task.get("title"),
                    "place_id": place.get("place_id"),
                    "place_name": place.get("name"),
                    "distance": route_result.get("distance"),
                    "duration_seconds": duration_seconds,
                    "duration_minutes": (
                        round(duration_seconds / 60, 1)
                        if duration_seconds is not None
                        else None
                    ),
                    "selected_option": best_option,
                    "all_options": options,

                })

                # 下一段路线从当前任务地点出发。
                current_coordinate = start_coordinate
                current_city_code = start_city_code
                current_task_index = task_index

                # 当前路线起点对应的任务索引。
                # None 表示从用户最初的起点出发。
                current_task_index = None

            except Exception as exc:
                warnings.append(
                    f"任务「{task.get('title')}」路线计算失败：{exc}"
                )

        total_travel_seconds = sum(
            item["duration_seconds"]
            for item in route_segments
            if item["duration_seconds"] is not None
        )

        return {
            "route_segments": route_segments,
            "execution_order": execution_order,
            "total_travel_seconds": total_travel_seconds,
            "total_travel_minutes": round(
                total_travel_seconds / 60,
                1,
            ),
            "warnings": warnings,
        }